"""Native correctness run of the published Dam Break schedule, with explicit GPU checkpoints."""
import argparse
import json
import math
from pathlib import Path
import platform
import struct
import subprocess
import tempfile

from check import HARNESS, ROOT, SHADERS, Plan, gpu_lease, grid, pack, pbf_constants, require
from provenance import check_unchanged, source_receipt
from dam_metrics import gate_counts, collision_failures


def f32(x):
    return struct.unpack("<f",struct.pack("<f",x))[0]


def make_dam(plan, ticks, count):
    steps, iterations = 2, 3
    edge = round(count**(1/3))
    s = f32(f32(.06)*f32((4096/count)**(1/3)))
    h = f32(2*s)
    radius = f32(f32(.45)*s)
    dt = f32(1/120)
    minimum = tuple(map(f32,(-1.6,0,-.8)))
    maximum = tuple(map(f32,(1.6,1.8,.8)))
    dims = tuple(math.ceil(f32(f32(high-low)/h)) for low,high in zip(minimum,maximum))
    x0 = f32(minimum[0]+f32(.1))
    z0 = f32(f32(-(edge-1)*s)*.5)
    positions = [(f32(x0+f32(i%edge*s)),f32(radius+f32((i//(edge*edge))*s)),
                  f32(z0+f32((i//edge%edge)*s))) for i in range(count)]
    published = plan.buffer("published",pack("4f",[(*p,1) for p in positions]))
    work_a = plan.buffer("work-a",bytes(count*16))
    work_b = plan.buffer("work-b",bytes(count*16))
    velocity = plan.buffer("velocity",bytes(count*16))
    delta = plan.buffer("delta",bytes(count*16))
    diagnostics = plan.buffer("density",bytes(count*16))
    gate = 0.
    opening_tick = 30
    samples = {}

    def evaluate(source, solve):
        constants, bindings, _ = grid(plan,"dam-",positions,(minimum,maximum),dims,h,resident=source)
        cfg = pbf_constants(constants)
        plan.dispatch("Constraints","DensityLambda",count,cfg,dict(bindings,_Data=diagnostics))
        if solve:
            plan.dispatch("Constraints","ComputeDelta",count,cfg,dict(bindings,_State=diagnostics,_Delta=delta))

    def snapshot(tick):
        selected = (published,velocity,diagnostics,"dam-events","dam-offsets","dam-ids")
        paths = {name:str(plan.folder/f"s{tick}-{name}.out") for name in selected}
        plan.snapshots[len(plan.operations)] = paths
        samples[tick] = (paths,published)

    evaluate(published,False)
    snapshot(0)
    for tick in range(1,ticks+1):
        for sub in range(steps):
            if tick > opening_tick:
                gate = min(f32(maximum[1]+2*radius),f32(gate+min(f32(1.5*dt),f32(.25*s))))
            cfg = dict(_Count=count,_Shape=0,_GateEnabled=1,_H=h,_Dt=dt,_Gravity=f32(-9.81),_Radius=radius,
                       _GateBottom=gate,_GateX=f32(-.12),_GateHalf=f32(.035),_ObstacleRadius=f32(.18),
                       _Min=minimum,_Max=maximum,_Obstacle=(.62,.30,0),_ObstacleTravel=(0.,0.,0.),_HalfBox=(.18,.21,.17))
            def motion(kernel, a, b, out):
                plan.dispatch("Motion",kernel,count,cfg,dict(_Source=a,_Other=b,_Output=out,_Events="dam-events"))
            read, write = work_a, work_b
            motion("Predict",published,velocity,read)
            for _ in range(iterations):
                evaluate(read,True)
                motion("ApplyCorrection",read,delta,write)
                read,write = write,read
            motion("CommitVelocity",published,read,velocity)
            work_a, published, work_b = published, read, write
            if sub == steps-1:
                evaluate(published,False)
        if tick in (opening_tick,60,90,120,180,240,ticks):
            snapshot(tick)
    return samples, dict(ticks=ticks,count=count,opening_after_tick=opening_tick,dt_tick=1/60,dt_substep=dt,
                         substeps=steps,iterations=iterations,radius=radius,h=h,grid_dims=dims)


def assess(samples, cfg):
    rows = []
    previously_downstream = set()
    for tick,(files,published) in samples.items():
        def values(name, code):
            return list(struct.iter_unpack("<"+code,Path(files[name]).read_bytes()))
        pos = values(published,"4f"); density = values("density","4f"); vel = values("velocity","4f")
        events = [v for (v,) in values("dam-events","I")]
        n = cfg["count"]
        require(all(math.isfinite(v) for buf in (pos,density,vel) for row in buf for v in row),"non-finite state")
        require(len(pos)==len(density)==len(vel)==n,"count")
        low = [min(v[d] for v in pos) for d in range(3)]
        high = [max(v[d] for v in pos) for d in range(3)]
        r = cfg["radius"]
        for d,(a,b) in enumerate(zip((-1.6,0,-.8),(1.6,1.8,.8))):
            require(low[d]>=a+r-2e-5 and high[d]<=b-r+2e-5,f"out of bounds tick {tick}: {low} {high}")
        require(events[:3]==[0,0,0],f"invalid/scatter diagnostics at {tick}: {events}")
        offsets = [o for (o,) in values("dam-offsets","I")]
        ids = [i for (i,) in values("dam-ids","I")]
        require(offsets[0]==0 and offsets[-1]==n and all(a<=b for a,b in zip(offsets,offsets[1:])),"invalid offsets")
        require(sorted(ids)==list(range(n)),"scatter lost IDs")
        positive = sorted(max(0,d[0]-1) for d in density)
        near_plane_violations, past = gate_counts(pos, r, tick <= cfg["opening_after_tick"])
        # Stable IDs make sampled return flow observable even when scatter order changes.
        obstacle_x, obstacle_y, obstacle_radius = .62, .30, .18+r
        downstream = {i for i,p in enumerate(pos) if p[0] > obstacle_x+obstacle_radius}
        returned = sum(pos[i][0] < obstacle_x-obstacle_radius for i in previously_downstream)
        previously_downstream.update(downstream)
        distances = [math.sqrt((p[0]-obstacle_x)**2+(p[1]-obstacle_y)**2+p[2]**2) for p in pos]
        rows.append(dict(tick=tick,bounds_min=low,bounds_max=high,
                         min_clearance_to_sphere=min(distances)-obstacle_radius,
                         sphere_penetrations=sum(d < obstacle_radius-2e-5 for d in distances),
                         closed_gate_violations=near_plane_violations,
                         particles_downstream_of_sphere=len(downstream),
                         previously_downstream_now_upstream=returned,
                         particles_at_sphere_contact=sum(abs(distance-obstacle_radius)<2e-5 for distance in distances),
                         max_speed=max(math.sqrt(sum(x*x for x in v[:3])) for v in vel),
                         particles_beyond_gate=past,mean_positive_compression=sum(positive)/n,
                         p95_positive_compression=positive[math.ceil(.95*n)-1],
                         max_positive_compression=positive[-1],events=events))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticks",type=int,default=120,choices=range(90,361),metavar="90..360")
    parser.add_argument("--count",type=int,default=4096,choices=(4096,16384,32768))
    parser.add_argument("--out",type=Path)
    parser.add_argument("--wait",type=int,default=120)
    args = parser.parse_args()
    files = [*sorted(SHADERS.glob("*.compute")),SHADERS/"Coordinates.hlsl"]
    files += [ROOT/"Assets/FluidLab/Simulation"/(f+".cs") for f in
              ("FluidParameters","GpuGrid","ParticleSystemGpu","SimulationDriver")]
    files += HARNESS + [Path(__file__).resolve(), Path(__file__).with_name("dam_metrics.py")]
    receipt = source_receipt(files) if args.out else {}
    with tempfile.TemporaryDirectory(prefix="fluidlab-dam-") as temp:
        folder = Path(temp)
        subprocess.run(["xcrun","clang","-fobjc-arc","-framework","Foundation","-framework","Metal",
                        Path(__file__).with_name("dispatch.m"),"-o",folder/"dispatch"],check=True)
        plan = Plan(folder)
        samples, cfg = make_dam(plan,args.ticks,args.count)
        with gpu_lease(args.wait) as fd:
            device = plan.submit(fd)
            result = assess(samples,cfg)
        failures = collision_failures(result)
        if result[-1]["particles_beyond_gate"] == 0:
            failures.append("Dam failed to flow after lifting")
        if receipt:
            check_unchanged(receipt)
        report = dict(scope="Native Metal compute schedule. Correctness checkpoints, without Unity, drawing or frame timing.",
                      os=platform.platform(),device=device,configuration=cfg,samples=result,assertion_failures=failures,validation_exit=int(bool(failures)),
                      event_order=["invalid grid inputs","invalid projected positions","scatter errors","correction cap"],
                      **receipt)
        text = json.dumps(report,indent=2,allow_nan=False)+"\n"
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            args.out.write_text(text)
        print(text)
        if failures:
            raise SystemExit("; ".join(failures))


if __name__ == "__main__":
    main()
