"""Verify the required F6.1 numerical/compile reports and retain the reviewed F6 archive."""
from functools import lru_cache
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence"
REVIEWED = "c9dfe5dc9b5ef2432a7d9be5b0449bc9080cbeab"
SIM = "Assets/Resources/FluidLab/Simulation/"
NATIVE = "tools/native_metal/"
PROVENANCE = NATIVE + "provenance.py"
HARNESS = {NATIVE + "check.py", NATIVE + "dispatch.m", PROVENANCE}
DAM = ("native-metal-dam4096", "native-metal-dam16384", "native-metal-dam32768", "native-metal-dam4096-long")
LEGACY = ("managed", "managed-raster", "native-metal-compute", *DAM)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


@lru_cache(None)
def blob_hash(commit, path):
    return sha256(git("show", commit + ":" + path)).hexdigest()


def verify_table(commit, table, required_paths, label, current):
    require(isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit),
            f"{label}: invalid generating commit")
    require(isinstance(table, dict) and table, f"{label}: missing or empty fingerprints")
    require(set(table) == required_paths, f"{label}: incomplete or unexpected source scope: {set(table) ^ required_paths}")
    subprocess.run(["git","merge-base","--is-ancestor",commit,"HEAD"],cwd=ROOT,check=True)
    for path, digest in table.items():
        require(isinstance(digest,str) and re.fullmatch(r"[0-9a-f]{64}",digest), f"{label}: invalid digest for {path}")
        require(blob_hash(commit,path) == digest, f"{label}: {path} differs from generating commit {commit}")
    if current:
        # Check each independently: unstaged changes can cancel a different staged edit.
        for args in (["--cached",commit], []):
            subprocess.run(["git","diff","--quiet",*args,"--",*sorted(required_paths)],cwd=ROOT,check=True)
        require(all((ROOT / p).is_file() for p in required_paths), f"{label}: missing source file")


def fingerprints(report_path, required_paths, current=True, commit_field="source_commit"):
    if not report_path.is_file():
        raise FileNotFoundError(f"Missing required report {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    require(isinstance(report.get("scope"), str) and report["scope"].strip(), f"{report_path}: missing scope")
    verify_table(report.get(commit_field), report.get("source_sha256"), required_paths, report_path, current)
    return report


def scopes():
    def files(pattern):
        return {p.relative_to(ROOT).as_posix() for p in ROOT.glob(pattern) if p.is_file()}
    managed = files("Assets/**/*.cs") | files("Assets/**/*.asmdef")
    pins = {"ProjectSettings/ProjectVersion.txt", "Packages/manifest.json"}
    compute = files(SIM + "*.compute") | files(SIM + "*.hlsl")
    raster = files("Assets/**/*.shader") | files("Assets/Resources/FluidLab/Rendering/*.hlsl")
    dam = compute | HARNESS | {NATIVE + "dam.py", NATIVE + "dam_metrics.py"}
    dam.update("Assets/FluidLab/Simulation/" + f + ".cs" for f in ("FluidParameters","GpuGrid","ParticleSystemGpu","SimulationDriver"))
    return {
        "managed": managed | pins | {"tools/check_managed.py", PROVENANCE},
        "managed-raster": raster | pins | {"tools/shader_check/raster.py", "tools/shader_check/dxc_stage.cpp", PROVENANCE},
        "reference-mac": files("reference/*.py") | {"reference/fixtures/pbf.json", PROVENANCE},
        "native-metal-ccd": HARNESS | {SIM + "Motion.compute", NATIVE + "ccd.py", "reference/fluid.py"},
        "native-metal-compute": compute | HARNESS | {SIM + "ReferenceFixture.json"},
        **{name: dam for name in DAM},
    }


def checked_measurements(actual, reference, label):
    """Require the recorded measurement fields, dimensions and finite numeric values."""
    if isinstance(reference, dict):
        require(isinstance(actual, dict) and reference.keys() <= actual.keys(), f"{label}: missing measurements")
        for key, value in reference.items():
            checked_measurements(actual[key], value, f"{label}.{key}")
    elif isinstance(reference, list):
        require(isinstance(actual, list) and len(actual) == len(reference), f"{label}: measurement dimensions differ")
        for value, template in zip(actual, reference):
            checked_measurements(value, template, label)
    elif isinstance(reference, (int, float)):
        require(type(actual) in (int, float) and math.isfinite(actual), f"{label}: invalid numeric result")
    else:
        require(isinstance(actual, type(reference)), f"{label}: wrong measurement type")


def compiler_results(name, report, archive):
    if name == "managed":
        required = archive["scopes"]
        actual = report.get("scopes", {})
        require(set(actual) == set(required), "Missing managed target")
        for mode, assemblies in required.items():
            records = actual[mode]
            names = {item["assembly"] for item in assemblies}
            require({r["assembly"] for r in records} == names and len(records) == len(names),
                    f"Missing assembly result for {mode}")
            require(all(r["compiler_exit"] == 0 and r["files"] > 0 for r in records), f"Failed compilation for {mode}")
    else:
        def key(row):
            return tuple(row[k] for k in ("shader", "pass", "stage", "entry", "api_branch"))
        rows = report.get("passes", [])
        expected = {key(row) for row in archive["passes"]}
        require({key(row) for row in rows} == expected and len(rows) == len(expected), "Incomplete raster stages")
        require(all(r["bytecode_bytes"] > 0 and re.fullmatch(r"[0-9a-f]{64}", r["sha256"]) for r in rows),
                "Invalid raster compiler output")


def result_contract(name, report, archive=None):
    if name in ("managed", "managed-raster"):
        compiler_results(name, report, archive)
    elif name == "reference-mac":
        require(report.get("system") == "Darwin" and report.get("test_cases", 0) >= 22, "Missing CPU run or tests")
        checked_measurements(report.get("results"), archive["results"], "CPU")
        sweep = report["results"].get("obstacle_sweep", {})
        require(sweep.get("corrected_forward_x_m", 0) < 0 < sweep.get("corrected_reverse_x_m", 0),
                "Missing bidirectional CPU crossing results")
        switching = report["results"]["floor_shape_switch"]
        require(all(switching[str(n)]["repaired_center_penetration_m"] == [0, 0] for n in (4096, 16384, 32768))
                and math.isclose(switching["32768"]["target_only_penetration_m"][1], .014),
                "Missing floor shape-switch regression")
    elif name == "native-metal-compute":
        checked_measurements(report.get("results"), archive["results"], "native Compute")
        results = report["results"]
        error = results["pbf"]["max_abs_error"]
        grid = results["grid"]
        require(results["probe"]["active"] == 67 and grid["offset_last"] == grid["particles"] > 0 and
                grid["matrix_entries"] == grid["particles"] ** 2, "Incomplete Compute readback")
        require(0 <= error["rho"] < .003 and 0 <= error["lambda_m2"] < 2e-6 and
                all(0 <= e < 2e-6 for e in error["delta_metres"].values()), "PBF fixture tolerance exceeded")
    elif name in DAM:
        n = int(name.split("dam")[1].split("-")[0])
        ticks = 360 if name.endswith("-long") else 120
        cfg, samples = report["configuration"], report["samples"]
        require(cfg["count"] == n and cfg["ticks"] == ticks and cfg["opening_after_tick"] == 30,
                f"{name}: incorrect workload")
        require([r["tick"] for r in samples] == [t for t in (0,30,60,90,120,180,240,360) if t <= ticks],
                f"{name}: missing checkpoint")
        for row in samples:
            checked_measurements(row, archive["samples"][0], name)
            require(row["sphere_penetrations"] == row["closed_gate_violations"] == 0 and
                    row["events"][:3] == [0,0,0] and row["events"][3] >= 0, f"{name}: collision or event failure")
        require(samples[-1]["particles_beyond_gate"] > 0, f"{name}: missing outflow")


MOTION_KERNELS = {"Predict", "ApplyCorrection", "CommitVelocity"}
GRID_KERNELS = {"Clear", "Count", "ScanBlock", "AddBases", "CloseOffsets", "Scatter"}
PBF_KERNELS = {"DensityLambda", "ComputeDelta"}


def completed_device(report, kernels):
    device = report.get("device", {})
    require(device.get("command_buffer") == "completed" and device.get("process_exit") == 0 and
            device.get("device") and device.get("dispatches", 0) > 0, "Incomplete Metal dispatch")
    msl = device.get("msl_sha256")
    require(isinstance(msl, dict) and set(msl) == kernels, "Incomplete Metal kernel fingerprints")
    for fingerprint in [device.get("host_sha256"), *msl.values()]:
        require(isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-f]{64}", fingerprint),
                "Invalid Metal executable or MSL fingerprint")


def ccd_failures(report):
    completed_device(report, MOTION_KERNELS)
    cases = report.get("cases", {})
    require(len(cases) == 28 and report.get("events") == [0,0,0,0] and
            report.get("tolerance_m") == report.get("tolerance_m_s") == 2e-5, "Incomplete CCD readback or changed tolerance")
    failures = set()
    for name, case in cases.items():
        expected, actual = case["expected"], case["observed"]
        require(len(actual) == len(expected) == 3 and all(math.isfinite(v) for v in actual + expected),
                f"{name}: invalid CCD coordinates")
        error = math.dist(actual, expected)
        require(math.isclose(error, case["error"], abs_tol=1e-14), f"{name}: recorded error differs from readback")
        if error > report["tolerance_m_s" if case["unit"] == "m/s" else "tolerance_m"]:
            failures.add(name)
    require(set(report["assertion_failures"]) == failures and report["validation_exit"] == int(bool(failures)),
            "CCD failures differ from readback")
    return failures


def historical_comparison(current):
    folder = EVIDENCE / "f61"
    shader = SIM + "Motion.compute"
    cpu = fingerprints(folder / "cpu-before-ccd.json", {"reference/fluid.py",shader}, False, "generatedFrom")
    require(cpu["generatedFrom"] == REVIEWED and {r["shape"] for r in cpu["cases"]} == {"sphere","box"} and
            all(r["regression"] == "FAIL" and r["observed"] == cpu["end"] and r["observed"] != r["expected"]
                for r in cpu["cases"]), "Missing reviewed CPU crossing failure")
    gate = fingerprints(folder / "native-gate-check-before.json", {NATIVE + "dam.py"}, False)
    require(gate["source_commit"] == REVIEWED and gate["actual_validation_exit"] == 0 and
            gate["expected_validation_exit"] == gate["expected_closed_gate_violations"] == 1 and
            gate["actual_particles_beyond_far_plane"] == 0 and gate["actual_assertion_failures"] == [] and
            gate["particle_x"] > gate["upstream_plane"] + gate["upstream_tolerance_m"], "Missing gate false-pass fixture")
    old = fingerprints(folder / "native-metal-before-ccd.json", {shader}, False)
    require(old["source_commit"] == REVIEWED, "Baseline used a different Motion shader")
    harness = {k:v for k,v in current["source_sha256"].items() if k != shader}
    verify_table(old.get("harness_commit"), old.get("harness_sha256"), set(harness), "baseline CCD harness", True)
    require(old["harness_sha256"] == harness, "CCD comparison used different harnesses")
    require(set(old["cases"]) == set(current["cases"]), "CCD fixtures differ between runs")
    for name, case in old["cases"].items():
        require(all(case[key] == current["cases"][name][key] for key in ("expected", "kernel", "unit")),
                f"{name}: CCD comparison changed the oracle")
    failures = ccd_failures(old)
    require({"sphere-high-speed", "box-high-speed", "sphere-moving-hit", "box-moving-hit"} <= failures and
            not ccd_failures(current), "Missing before/after CCD regression")


def check():
    archive = {}
    for name in (*LEGACY, "reference-mac", "reference-windows", "native-metal-before-gate-fix"):
        path = EVIDENCE / (name + ".json")
        rel = path.relative_to(ROOT).as_posix()
        # Git normalizes the legacy Windows report from CRLF on its producing machine.
        require(path.is_file() and git("hash-object", "--path", rel, str(path)).strip() ==
                git("rev-parse", REVIEWED + ":" + rel).strip(), f"Missing or modified historical evidence: {name}")
        archive[name] = json.loads(path.read_text(encoding="utf-8"))
    reports = {}
    for name, required in scopes().items():
        generation = "f62" if name in (*DAM, "managed", "managed-raster", "reference-mac") else "f61"
        report = fingerprints(EVIDENCE / generation / (name + ".json"), required)
        reports[name] = report
        if name in DAM:
            completed_device(report, GRID_KERNELS | PBF_KERNELS | MOTION_KERNELS)
        elif name == "native-metal-compute":
            completed_device(report, GRID_KERNELS | PBF_KERNELS | {"Predict", "TransformIds", "NeighborMatrix"})
        if name in DAM or name == "native-metal-ccd":
            require(report.get("validation_exit") == 0 and report.get("assertion_failures") == [], f"{name}: failed validation")
        result_contract(name, report, archive.get(name))
    historical_comparison(reports["native-metal-ccd"])
    print("Passed required result contracts, source scopes, generating commits and before/after evidence")
