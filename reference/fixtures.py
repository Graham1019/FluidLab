"""Produce and compare the portable JsonUtility fixture (each array is in stable ID order)."""
import argparse
import json
import math
from pathlib import Path

from .fluid import Model, constraints

FIXTURE = Path(__file__).parent / "fixtures/pbf.json"
POSITIONS = [(-.056,.52,.013),(-.007,.547,-.004),(.049,.506,.006),
             (.03,.584,-.032),(.083,.594,.029),(-.050,.52,.013),(.41,.509,-.021)]


def vector(v):
    return dict(zip("xyz",v))


def generate():
    data={"positions": [vector(p) for p in POSITIONS]}
    for name,pressure in (("on",True),("off",False)):
        rho,lam,dp=constraints(POSITIONS,Model(),pressure)
        data[name]={"rho":rho,"lambda":lam,"delta":[vector(v) for v in dp]}
    return data


def close(actual, expected, atol, location):
    if not math.isfinite(actual) or abs(actual-expected)>atol+5e-5*abs(expected):
        raise AssertionError(f"{location}: observed {actual!r}, expected {expected!r}")


def compare(actual, expected):
    if len(actual["positions"])!=len(expected["positions"]):
        raise AssertionError("fixture input count")
    for i,(a,e) in enumerate(zip(actual["positions"],expected["positions"])):
        for axis in "xyz":
            close(a[axis],e[axis],1e-7,f"positions[{i}].{axis}")
    for case in ("on","off"):
        for key,atol in (("rho",.02),("lambda",1e-7),("delta",2e-5)):
            values = actual[case][key]
            target = expected[case][key]
            if len(values)!=len(target):
                raise AssertionError(f"{case}.{key} count")
            for i,(a,e) in enumerate(zip(values,target)):
                label=f"{case}.{key}[{i}]"
                if key=="delta":
                    for axis in "xyz":
                        close(a[axis],e[axis],atol,label+"."+axis)
                else:
                    close(a,e,atol,label)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true")
    mode.add_argument("--compare",type=Path,help="GPU JSON dump, same schema as fixtures/pbf.json")
    args=parser.parse_args()
    expected=generate()
    if args.generate:
        FIXTURE.write_text(json.dumps(expected,indent=2,allow_nan=False)+"\n", encoding="utf-8")
    else:
        compare(json.loads(args.compare.read_text(encoding="utf-8")),expected)
        print("PBF rows match the independent double oracle within the recorded tolerances.")


if __name__=="__main__":
    main()
