"""Exercise reviewed or current Motion HLSL with the same double-precision oracle."""
import argparse
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from check import HARNESS, HOST, ROOT, SHADERS, Plan, gpu_lease, pack
from provenance import check_unchanged, digest, source_receipt

sys.path.insert(0, str(ROOT))
from reference.fluid import add, scale, sub, sweep_sphere, sweep_box

REVIEWED = "c9dfe5dc9b5ef2432a7d9be5b0449bc9080cbeab"
CENTER = (0., .75, 0.)
ZERO = (0., 0., 0.)
RADIUS = 1/32
SPHERE = 3/16
HALF_BOX = (3/16, 5/32, 1/8)
DT = 1/120
TOLERANCE = 2e-5


def add_cases(plan):
    expected = {}
    events = plan.buffer("events", bytes(16))
    plan.output(events)

    def exercise(shape, label, a, b, *, kernel="Predict", old=ZERO, new=ZERO):
        name = shape + "-" + label
        a, b = add(CENTER, a), add(CENTER, b)
        old, new = add(CENTER, old), add(CENTER, new)
        travel = sub(new, old)
        initial = plan.buffer(name+"-start", pack("4f", [(*a, 1)]))
        step = sub(b, a)
        if kernel == "Predict":
            step = scale(step, 1/DT)
        else:
            if math.dist(b, a) > .06:
                raise ValueError("Fixture would exceed production correction cap")
            old = new  # Constraint iterations occur after the obstacle has arrived.
        other = plan.buffer(name+"-other", pack("4f", [(*step, 0)]))
        output = plan.buffer(name, bytes(16))
        settings = dict(_Count=1, _Shape=int(shape=="box"), _GateEnabled=0, _H=.12, _Dt=DT,
                        _Gravity=0., _Radius=RADIUS, _GateBottom=2., _GateX=-.12, _GateHalf=.035,
                        _ObstacleRadius=SPHERE, _Min=(-1.6,0.,-.8), _Max=(1.6,1.8,.8),
                        _Obstacle=new, _HalfBox=HALF_BOX, _ObstacleTravel=travel)
        plan.dispatch("Motion", kernel, 1, settings, dict(_Source=initial, _Other=other, _Output=output, _Events=events))
        plan.output(output)
        target = (sweep_sphere(a,b,old,new,RADIUS+SPHERE) if shape=="sphere" else
                  sweep_box(a,b,old,new,tuple(size+RADIUS for size in HALF_BOX)))
        expected[name] = dict(kernel=kernel, expected=target)
        if label == "initial-overlap":
            velocity = plan.buffer(name+"-velocity", bytes(16))
            plan.dispatch("Motion", "CommitVelocity", 1, settings,
                          dict(_Source=initial, _Other=output, _Output=velocity, _Events=events))
            plan.output(velocity)
            expected[velocity] = dict(kernel="CommitVelocity", expected=ZERO)

    for shape in ("sphere", "box"):
        h = (SPHERE if shape == "sphere" else HALF_BOX[1]) + RADIUS
        exercise(shape, "high-speed", (-.5,0.,0.), (.5,0.,0.))
        exercise(shape, "reverse", (.5,0.,0.), (-.5,0.,0.))
        exercise(shape, "graze-hit", (-.5,h-.003,0.), (.5,h-.003,0.))
        exercise(shape, "tangent", (-.5,h,0.), (.5,h,0.))
        exercise(shape, "graze-miss", (-.5,h+.003,0.), (.5,h+.003,0.))
        exercise(shape, "initial-overlap", ZERO, ZERO)
        exercise(shape, "near-rest", (-.3,0.,0.), (-.3+1e-10,0.,0.))
        exercise(shape, "moving-hit", ZERO, ZERO, old=(-.5,0.,0.), new=(.5,0.,0.))
        exercise(shape, "comoving-clear", (-.3,0.,0.), (.7,0.,0.), old=(-.6,0.,0.), new=(.4,0.,0.))
        exercise(shape, "correction-freezes-obstacle", ZERO, ZERO, kernel="ApplyCorrection",
                 old=(-.5,0.,0.), new=(.5,0.,0.))
        exercise(shape, "resting-inward", (-(SPHERE+RADIUS),0.,0.), (-.18,0.,0.), kernel="ApplyCorrection")
        exercise(shape, "resting-outward", (-(SPHERE+RADIUS),0.,0.), (-.23,0.,0.), kernel="ApplyCorrection")
    exercise("sphere", "correction-chord", (-.028,SPHERE+RADIUS-.0008,0.), (.028,SPHERE+RADIUS-.0008,0.), kernel="ApplyCorrection")
    exercise("box", "correction-corner", (-.23,.1775,0.), (-.2,.1975,0.), kernel="ApplyCorrection")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewed-baseline", action="store_true", help="Exercise Motion.compute extracted from the reviewed commit")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--wait", type=int, default=120)
    args = parser.parse_args()
    shader = SHADERS / "Motion.compute"
    harness = HARNESS + [Path(__file__).resolve(), ROOT/"reference/fluid.py"]
    with tempfile.TemporaryDirectory(prefix="fluidlab-ccd-") as tmp:
        folder = Path(tmp)
        source_dir = SHADERS
        harness_receipt = source_receipt(harness) if args.reviewed_baseline and args.out else {}
        if args.reviewed_baseline:
            source_dir = folder
            name = shader.relative_to(ROOT).as_posix()
            archived = folder / shader.name
            archived.write_bytes(subprocess.check_output(["git","show", REVIEWED+":"+name], cwd=ROOT))
            receipt = dict(source_commit=REVIEWED, source_sha256={name:digest(archived)},
                           harness_commit=harness_receipt.get("source_commit"),
                           harness_sha256=harness_receipt.get("source_sha256"),
                           generated_utc=harness_receipt.get("generated_utc"))
        elif args.out:
            receipt = source_receipt([shader] + harness)
        else:
            receipt = {}
        subprocess.run(["xcrun","clang","-fobjc-arc","-framework","Foundation","-framework","Metal",
                        HOST,"-o",folder/"dispatch"], check=True)
        plan = Plan(folder, source_dir)
        cases = add_cases(plan)
        with gpu_lease(args.wait) as fd:
            device = plan.submit(fd)
            failures = []
            for name, case in cases.items():
                observed, = plan.values(name,"4f")
                error = math.dist(case["expected"], observed[:3])
                velocity = case["kernel"] == "CommitVelocity"
                case.update(observed=observed[:3], error=error, unit="m/s" if velocity else "m")
                if observed[3] != (0. if velocity else 1.) or not error <= TOLERANCE:
                    failures.append(name)
            events = [v for (v,) in plan.values("events","I")]
            if any(events):
                failures.append("unexpected diagnostic counters")
        if args.out:
            check_unchanged(harness_receipt if args.reviewed_baseline else receipt)
        report = dict(scope="Native Metal Predict and ApplyCorrection readback against independent CPU double sweeps.",
                      os=platform.platform(), device=device, tolerance_m=TOLERANCE, tolerance_m_s=TOLERANCE, cases=cases, events=events,
                      assertion_failures=failures, validation_exit=int(bool(failures)), **receipt)
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            args.out.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
        print(f"{device['device']} directed CCD: {len(cases)} cases; {len(failures)} failures: {', '.join(failures)}")
        return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
