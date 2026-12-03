"""Run all tiers on the same non-Development Player and reduce full-frame raw timings."""
import argparse
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

import package_player as package

ROOT = Path(__file__).resolve().parents[1]
TIERS = (4096, 16384, 32768)
METRICS = ("wallMs", "cpuSubmitMs", "cpuFrameMs", "mainThreadMs", "renderThreadMs", "gpuFrameMs")


def statistics_ms(values):
    finite = sorted(x for x in values if math.isfinite(x) and x>0)
    if not finite:
        return {"status":"unavailable", "n":0}
    return {"n":len(finite), "mean":statistics.mean(finite), "median":statistics.median(finite),
            "p95":finite[math.ceil(.95*len(finite))-1]}


def checked_request(folder, job, expected, payload, count):
    receipt = json.loads((folder / "evidence-receipt.json").read_text(encoding="utf-8"))
    request = receipt["request"]
    if (request["job"] != job or request["build"] != expected or request["payloadSha256"] != payload
            or request["particles"] != count or not request["runId"]):
        raise ValueError("Invocation receipt differs from the benchmark candidate or workload")
    return request, receipt["filesSha256"]


def summarize(folder, count, warm, sample, expected, payload):
    request, hashes = checked_request(folder, "bench", expected, payload, count)
    rounds = []
    comparable = None
    for number in range(1,4):
        path = folder/f"round-{number}.json"
        if package.digest(path) != hashes[path.name]:
            raise ValueError("Benchmark round differs from the validated runtime evidence")
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if raw["build"] != expected or raw["runId"] != request["runId"]:
            raise ValueError("Benchmark round came from a different build or invocation")
        rows = raw.pop("samples")
        ticks = list(range(warm+1, warm+sample+1))
        if ([x["tick"] for x in rows] != ticks or raw["sampleTicks"] != sample or raw["warmTicks"] != warm or
                raw["particles"] != count or raw["round"] != number or raw["development"] or
                raw["build"]["configuration"]!="Release" or raw["api"]=="Null" or raw["allocatedBufferBytes"]<=0):
            raise ValueError(f"Wrong Player or workload in {folder} round {number}")
        stamped = [row["timingTimestamp"] for row in rows if row["timingTimestamp"]]
        if any(b<=a for a,b in zip(stamped,stamped[1:])):
            raise ValueError("Repeated or unordered FrameTimingManager records")
        if any(not math.isfinite(row["wallMs"]) or row["wallMs"]<=0 for row in rows):
            raise ValueError("Invalid wall clock intervals")
        if not math.isclose(sum(row["wallMs"] for row in rows)/1000,raw["sampleSeconds"],rel_tol=.00001):
            raise ValueError("Raw frame durations do not cover the reported sample window")
        metrics = {key:statistics_ms(x[key] for x in rows) for key in METRICS}
        raw["metricsMs"] = metrics
        key = {k:raw[k] for k in ("width","height","gpu","api","build","cameraPosition","cameraEuler",
                                  "tickSeconds","substeps","iterations","preset","view")}
        if comparable is not None and key != comparable:
            raise ValueError("Player conditions differ between rounds")
        comparable = key
        rounds.append(raw)
    return comparable, rounds


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--player", type=Path, required=True)
    p.add_argument("--expected-sha", default="HEAD", help="candidate commit to verify before every invocation")
    p.add_argument("--target", choices=("StandaloneOSX","StandaloneWindows64"), required=True)
    p.add_argument("--out", type=Path, default=ROOT/"Artifacts/benchmark")
    p.add_argument("--timeout", type=int, default=3600, help="seconds per tier Player invocation")
    p.add_argument("--wait",type=int,default=120,help="seconds waiting for the shared GPU lease")
    args = p.parse_args()
    if not args.player.is_file():
        p.error("Point --player to the native executable in the compliant build")
    expected = package.resolve_commit(args.expected_sha)
    _, build, payload = package.verify_player(args.player, args.target, expected)
    args.out.mkdir(parents=True,exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="run-",dir=args.out)).resolve()
    # Establish numerical and graphical correctness in a different process before timed tiers.
    subprocess.run([sys.executable, ROOT/"tools/run.py", "validate", "--player", args.player.resolve(),
                    "--target", args.target, "--expected-sha", expected, "--count", "4096", "--out", folder/"preflight-4096",
                    "--wait", str(args.wait), "--timeout", str(args.timeout)], check=True)
    checked_request(folder/"preflight-4096", "validate", build, payload, 4096)
    warm, sample = 360, 900
    for attempt in range(1,5):
        series, condition = {}, None
        next_warm, next_sample = warm, sample
        for tier in TIERS:
            dst = folder/f"attempt-{attempt}"/str(tier)
            env = dict(os.environ, FLUIDLAB_WARM_TICKS=str(warm), FLUIDLAB_SAMPLE_TICKS=str(sample))
            subprocess.run([sys.executable, ROOT/"tools/run.py", "bench", "--player", args.player.resolve(),
                            "--target", args.target, "--expected-sha", expected, "--count", str(tier), "--out", dst,
                            "--wait",str(args.wait),"--timeout",str(args.timeout)], check=True, env=env)
            facts, rounds = summarize(dst,tier,warm,sample,build,payload)
            if condition is not None and facts != condition:
                raise ValueError("Cross-tier frame configuration or build identity drift")
            condition = facts
            for r in rounds:
                if r["warmSeconds"]<5:
                    next_warm = max(next_warm, math.ceil(6*warm/max(.001,r["warmSeconds"])))
                if r["sampleSeconds"]<10:
                    next_sample = max(next_sample, math.ceil(12*sample/max(.001,r["sampleSeconds"])))
            if (next_warm, next_sample)!=(warm,sample):
                break
            series[tier] = rounds
        if (next_warm, next_sample)==(warm,sample):
            report = {"payloadSha256":payload, "conditions":condition, "tierRounds":series, "tickRangeInclusive":[warm+1,warm+sample],
                      "rawRoot":f"attempt-{attempt}", "passGpuMs":"unavailable"}
            (folder/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
            print(folder/"summary.json")
            return
        warm,sample = next_warm,next_sample
        if max(warm,sample)>65536:
            break
    raise SystemExit("Sampling windows were too short. Partial attempts preserved at "+str(folder))


if __name__=="__main__":
    main()
