#!/usr/bin/env python3
"""Dispatch the project's HLSL via glslang + SPIRV-Cross on a real macOS Metal device."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
from pathlib import Path
import platform
import struct
import subprocess
import tempfile
import time

from provenance import ROOT, check_unchanged, digest, source_receipt

HOST = Path(__file__).with_name("dispatch.m")
HARNESS = [Path(__file__).resolve(), HOST, Path(__file__).with_name("provenance.py")]
SHADERS = ROOT / "Assets/Resources/FluidLab/Simulation"
LOCK = Path.home() / "Library/Caches/GrahamGraphicsLab/gpu-validation.lock"


@contextmanager
def gpu_lease(wait):
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait
    with LOCK.open("a+b") as handle:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"Shared GPU resource busy: {LOCK}")
                time.sleep(1)
        # Child inherits the file description, retaining the OS lease until it exits.
        yield handle.fileno()


def pack(code, rows):
    return b"".join(struct.pack("<" + code, *row) for row in rows)


def require(ok, label):
    if not ok:
        raise ValueError(label)


class Plan:
    def __init__(self, folder, shaders=SHADERS):
        self.folder = folder
        self.shaders = shaders
        self.kernels = {}
        self.reflection = {}
        self.buffers = {}
        self.reads = {}
        self.operations = []
        self.snapshots = {}

    def buffer(self, name, data):
        path = self.folder / (name + ".input")
        path.write_bytes(data)
        self.buffers[name] = str(path)
        return name

    def output(self, name):
        self.reads[name] = str(self.folder / (name + ".output"))

    def values(self, name, code):
        return list(struct.iter_unpack("<"+code,Path(self.reads[name]).read_bytes()))

    def dispatch(self, shader, entry, count, constants, bindings):
        if entry not in self.kernels:
            spv = self.folder / (entry + ".spv")
            msl = self.folder / (entry + ".metal")
            subprocess.run(["glslang","-D","-e",entry,"-S","comp","-V","--auto-map-bindings",
                            "--hlsl-offsets","-o",spv,self.shaders/(shader+".compute")],check=True,stdout=subprocess.DEVNULL)
            self.reflection[entry] = json.loads(subprocess.check_output(["spirv-cross",spv,"--reflect"]))
            subprocess.run(["spirv-cross",spv,"--msl","--msl-version","23000","--msl-decoration-binding",
                            "--rename-entry-point",entry,"fluidMain","comp","--output",msl],check=True)
            self.kernels[entry] = str(msl)
        info = self.reflection[entry]
        width, height, depth = info["entryPoints"][0]["workgroup_size"]
        require((height, depth) == (1, 1), entry+" expects a 1D group")
        slots = {b["binding"]:bindings[b["name"]] for b in info["ssbos"]}
        for b in info.get("ubos",[]):
            data = bytearray((b["block_size"]+15)//16*16)
            for member in info["types"][b["type"]]["members"]:
                name, kind = member["name"], member["type"]
                code = {"int":"i","float":"f","vec3":"3f","ivec3":"3i"}[kind]
                value = constants[name]
                args = value if isinstance(value,tuple) else (value,)
                struct.pack_into("<"+code,data,member["offset"],*args)
            uniform = "uniform-"+hashlib.sha256(data).hexdigest()
            if uniform not in self.buffers:
                self.buffer(uniform,data)
            slots[b["binding"]] = uniform
        self.operations.append(dict(kernel=entry,width=width,groups=(count+width-1)//width,bindings=slots))

    def submit(self, fd):
        path = self.folder / "plan.json"
        info = self.folder / "device.json"
        path.write_text(json.dumps(dict(kernels=self.kernels,buffers=self.buffers,reads=self.reads,
                                        operations=self.operations,snapshots=self.snapshots,device_output=str(info))))
        result = subprocess.run([self.folder/"dispatch",path],check=True,timeout=180,pass_fds=(fd,))
        return dict(json.loads(info.read_text()), process_exit=result.returncode,
                    host_sha256=digest(self.folder / "dispatch"),
                    msl_sha256={entry:digest(Path(file)) for entry,file in self.kernels.items()})


def grid(plan, tag, positions, domain, dims, support, resident=None):
    minimum, maximum = domain
    n, cells = len(positions), math.prod(dims)
    inputs = dict(_Min=minimum,_Max=maximum,_H=support,_Dims=dims,_Cells=cells,_Count=n,_Length=cells)
    def create(name, size):
        key = tag+name
        return key if key in plan.buffers else plan.buffer(key,bytes(size))
    points = resident or plan.buffer(tag+"pos",pack("4f",[(*p,1) for p in positions]))
    counts, cursors = create("counts",4*cells), create("cursors",4*cells)
    ids, events = create("ids",4*n), create("events",16)
    offsets = create("offsets",4*(cells+1))
    def run(entry, items, **bindings):
        plan.dispatch("Grid",entry,items,inputs,bindings)
    run("Clear",cells,_Counts=counts,_Cursors=cursors)
    run("Count",n,_Positions=points,_Events=events,_Counts=counts)
    levels = []
    length, source = cells, counts
    while True:
        groups = (length+127)//128
        level = len(levels)
        prefix = offsets if level == 0 else create(f"prefix{level}",4*length)
        totals = create(f"totals{level}",4*groups)
        inputs["_Length"] = length
        run("ScanBlock",length,_Input=source,_Prefix=prefix,_Totals=totals)
        levels.append((length,prefix))
        if groups == 1:
            break
        length, source = groups, totals
    for level in reversed(range(len(levels)-1)):
        length, prefix = levels[level]
        inputs["_Length"] = length
        run("AddBases",length,_Prefix=prefix,_Bases=levels[level+1][1])
    run("CloseOffsets",1,_Prefix=offsets,_Input=counts)
    run("Scatter",n,_Positions=points,_Offsets=offsets,_Cursors=cursors,_Ids=ids,_Events=events)
    for name in (counts,offsets,ids,events):
        plan.output(name)
    return inputs, dict(_Positions=points,_Offsets=offsets,_Ids=ids), len(levels)


def pbf_constants(inputs):
    h = inputs["_H"]
    poly = 315/(64*math.pi*h**3)
    lattice = sum(poly*max(0,1-(x*x+y*y+z*z)/4)**3
                  for x in range(-2,3) for y in range(-2,3) for z in range(-2,3))
    return dict(inputs,_Poly=poly,_Spiky=-45/(math.pi*h**4),_InvH2=1/h**2,_Volume=1/lattice,
                _Epsilon=.1/h**2,_K=.0001*h*h,_InvWq=1/(poly*(1-.09)**3))


def points_for_grid():
    # Binary coordinates give an exact support boundary and exact maximum-bound case.
    h = 1/32
    dims = (67,5,51)
    maximum = tuple(d*h for d in dims)
    points = [(h,h,h),(2*h,h,h),(.99*h,.99*h,.99*h),(1.01*h,1.01*h,1.01*h),
              (0,0,0),maximum]+[(h*.5,h*.5,h*.5)]*70
    for i in range(55):
        points.append(tuple(((i*j) % d + .25)*h for d,j in zip(dims,(13,7,17))))
    return points, ((0,0,0),maximum), dims, h


def make_plan(plan, fixture):
    records = [(i,0,100,0xABCD) for i in range(68)]
    probe = plan.buffer("probe",pack("4I",records))
    plan.dispatch("Probe","TransformIds",67,{"_Count":67},{"_Probe":probe})
    plan.output(probe)
    points, domain, dims, h = points_for_grid()
    g, bind, levels = grid(plan,"stress-",points,domain,dims,h)
    matrix = plan.buffer("matrix",bytes(len(points)**2*4))
    plan.dispatch("Constraints","NeighborMatrix",len(points),pbf_constants(g),dict(bind,_Matrix=matrix))
    plan.output(matrix)
    points = [tuple(p[k] for k in "xyz") for p in fixture["positions"]]
    g, bind, _ = grid(plan,"pbf-",points,((-1.6,0,-.8),(1.6,1.8,.8)),(27,15,14),.12)
    settings = pbf_constants(g)
    data = plan.buffer("density",bytes(16*len(points)))
    plan.dispatch("Constraints","DensityLambda",len(points),settings,dict(bind,_Data=data))
    plan.output(data)
    for mode, pressure in (("on",settings["_K"]),("off",0)):
        delta = plan.buffer("delta-"+mode,bytes(16*len(points)))
        plan.dispatch("Constraints","ComputeDelta",len(points),dict(settings,_K=pressure),dict(bind,_State=data,_Delta=delta))
        plan.output(delta)
    # Motion fixture checks gravity and both fallback directions at obstacle centers.
    settings = dict(g,_Shape=0,_GateEnabled=0,_Count=2,_Dt=1/120,_Gravity=-9.81,
                    _Radius=.027,_GateBottom=2.,_GateX=-.12,_GateHalf=.035,_ObstacleRadius=.18,
                    _Obstacle=(.5,.5,.5),_ObstacleTravel=(0.,0.,0.),_HalfBox=(.18,.21,.17))
    initial = plan.buffer("motion-pos",pack("4f",[(0,1,0,1),(.5,.5,.5,1)]))
    zeros = plan.buffer("motion-zero",bytes(32))
    events = plan.buffer("motion-events",bytes(16))
    for name, shape, gravity in (("gravity",0,-9.81),("sphere",0,0),("box",1,0)):
        out = plan.buffer("motion-"+name,bytes(32))
        plan.dispatch("Motion","Predict",2,dict(settings,_Shape=shape,_Gravity=gravity),
                      dict(_Source=initial,_Other=zeros,_Output=out,_Events=events))
        plan.output(out)
    approaching = plan.buffer("gate-approach",pack("4f",[(-.3,.5,0,1)]))
    fast = plan.buffer("gate-speed",pack("4f",[(40,0,0,0)]))
    for name, bottom in (("closed",0),("raised",1)):
        out = plan.buffer("gate-"+name,bytes(16))
        plan.dispatch("Motion","Predict",1,dict(settings,_Count=1,_Gravity=0,_GateEnabled=1,_GateBottom=bottom),
                      dict(_Source=approaching,_Other=fast,_Output=out,_Events=events))
        plan.output(out)
    return levels


def assess(plan, fixture, levels):
    probe = plan.values("probe","4I")
    require(probe[:-1] == [(3*i+7,i,155,0xABCD) for i in range(67)],"probe values")
    require(probe[-1] == (67,0,100,0xABCD),"probe dispatch tail guard")
    points, _, dims, h = points_for_grid()
    n = len(points)
    buckets = [[] for _ in range(math.prod(dims))]
    for i,p in enumerate(points):
        x,y,z = (min(math.floor(v/h),d-1) for v,d in zip(p,dims))
        buckets[(z*dims[1]+y)*dims[0]+x].append(i)
    offsets = [x for (x,) in plan.values("stress-offsets","I")]
    ids = [x for (x,) in plan.values("stress-ids","I")]
    counts = [x for (x,) in plan.values("stress-counts","I")]
    require(offsets[0]==0 and offsets[-1]==n,"scan sentinels")
    for cell,bucket in enumerate(buckets):
        require(counts[cell]==len(bucket) and offsets[cell+1]-offsets[cell]==counts[cell],"bucket size")
        require(sorted(ids[offsets[cell]:offsets[cell+1]])==bucket,"scatter membership")
    neighbors = [x for (x,) in plan.values("matrix","I")]
    for i,p in enumerate(points):
        expected = [int(i!=j and sum((a-b)**2 for a,b in zip(p,q))<h*h) for j,q in enumerate(points)]
        require(neighbors[i*n:(i+1)*n]==expected,f"neighbor matrix row {i}")
    for tag in ("stress-","pbf-"):
        require(plan.values(tag+"events","I")==[(0,)]*4,tag+"grid diagnostics")
    motion = {}
    for output,i,xyz in (("gravity",0,(0,1-9.81/120**2,0)),("sphere",1,(.707,.5,.5)),("box",1,(.5,.5,.697))):
        obs = plan.values("motion-"+output,"4f")[i][:3]
        require(max(abs(a-b) for a,b in zip(xyz,obs))<2e-6,output+" projected position")
        motion[output]=obs
    for name,expected in (("closed",-.12-.035-.027),("raised",-.3+40/120)):
        observed = plan.values("gate-"+name,"4f")[0][0]
        require(abs(observed-expected)<2e-5,f"Swept {name} gate: observed {observed}, expected {expected}")
        motion["fast_gate_"+name+"_x"] = observed
    data = plan.values("density","4f")
    rho = [v[0]*1000 for v in data]
    lambdas = [v[2] for v in data]
    rho_error = max(abs(a-b) for a,b in zip(rho,fixture["on"]["rho"]))
    lambda_error = max(abs(a-b) for a,b in zip(lambdas,fixture["on"]["lambda"]))
    require(rho_error<.003 and lambda_error<2e-6,"PBF density or lambda differs from double fixture")
    deltas = {}
    samples = {}
    for mode in ("on","off"):
        actual = plan.values("delta-"+mode,"4f")
        expected = fixture[mode]["delta"]
        error = max(abs(a[d]-e[k]) for a,e in zip(actual,expected) for d,k in enumerate("xyz"))
        require(error<2e-6,"PBF delta "+mode+" differs from double fixture")
        deltas[mode] = error
        samples[mode] = actual[0][:3]
    require(abs(samples["on"][0]-samples["off"][0])>1e-5,"artificial pressure did not change GPU delta")
    return dict(probe=dict(first=probe[0],last=probe[-2],tail_guard=probe[-1],active=67,stride=16,group_width=64),
                grid=dict(cells=len(counts),particles=n,scan_levels=levels,offset_last=offsets[-1],
                          max_bucket=max(counts),matrix_entries=n*n,directed_neighbors=sum(neighbors)),
                motion=motion,pbf=dict(particles=len(data),first_rho=rho[0],first_lambda=lambdas[0],
                                      first_delta=samples,max_abs_error=dict(rho=rho_error,lambda_m2=lambda_error,
                                                                             delta_metres=deltas)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-only",action="store_true",help="Compile the host and translate HLSL without using the GPU.")
    parser.add_argument("--out",type=Path,help="Write validated JSON evidence.")
    parser.add_argument("--wait",type=int,default=120)
    args = parser.parse_args()
    fixture_path = SHADERS/"ReferenceFixture.json"
    files = [*SHADERS.glob("*.compute"), SHADERS/"Coordinates.hlsl", fixture_path] + HARNESS
    receipt = source_receipt(files) if args.out else {}
    fixture = json.loads(fixture_path.read_text())
    with tempfile.TemporaryDirectory(prefix="fluidlab-metal-") as temp:
        folder = Path(temp)
        subprocess.run(["xcrun","clang","-fobjc-arc","-Wall","-Wextra","-framework","Foundation","-framework","Metal",
                        Path(__file__).with_name("dispatch.m"),"-o",folder/"dispatch"],check=True)
        plan = Plan(folder)
        levels = make_plan(plan,fixture)
        if args.prepare_only:
            print(f"Prepared {len(plan.kernels)} kernels and {len(plan.operations)} ordered dispatches")
            return
        with gpu_lease(args.wait) as fd:
            device = plan.submit(fd)
            results = assess(plan,fixture,levels)
        if receipt:
            check_unchanged(receipt)
        report = dict(scope="Native Metal compute fixture; independent of Unity, Render Graph and Player.",
                      os=platform.platform(), device=device,
                      glslang=subprocess.check_output(["glslang","--version"],text=True).splitlines()[0],
                      results=results, **receipt)
        encoded = json.dumps(report,indent=2,allow_nan=False)+"\n"
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            args.out.write_text(encoded)
        print(encoded)


if __name__ == "__main__":
    main()
