"""Single owner of local Unity invocations and the shared graphics lease."""
import argparse
import hashlib
import json
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import stat
import struct
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

import package_player as package

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Artifacts"
VERSION = (ROOT / "ProjectSettings/ProjectVersion.txt").read_text().splitlines()[0].split()[1]
DEFAULT_EDITOR = Path("/Applications/Unity/Hub/Editor") / VERSION / "Unity.app/Contents/MacOS/Unity"
TESTS = {
    "edit-tests": {"FluidLab.Tests.ProjectTests.PipelineAssetsAndShadersResolve",
                   "FluidLab.Tests.ProjectTests.InitializePreservesFrozenInputs",
                   "FluidLab.Tests.ProjectTests.WaterNormalsStagesCompile",
                   "FluidLab.Tests.ProjectTests.SavedLabOwnsExactlyOneSimulationAndGameCamera"},
    "play-tests": {"FluidLab.Tests.ComputeTests.TypedBufferRoundTrip",
                   "FluidLab.Tests.ComputeTests.SwitchingFloorSphereToBoxKeepsParticleClear",
                   "FluidLab.Tests.ComputeTests.NumericFixturesAndLongRun"},
}
LOCK = Path.home() / "Library/Caches/GrahamGraphicsLab/gpu-validation.lock"


@contextmanager
def lease(path, timeout):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        deadline = time.monotonic() + timeout
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (BlockingIOError, PermissionError):
                if time.monotonic() >= deadline:
                    raise SystemExit(f"Busy: {path}. Retry after the current owner exits.")
                time.sleep(1)
        yield handle


def run_child(argv, timeout, env, handle, cwd):
    print("Launching", argv[0], flush=True)
    child = subprocess.Popen([str(v) for v in argv], cwd=cwd, env=env,
                             start_new_session=(os.name != "nt"),
                             pass_fds=() if os.name == "nt" else (handle.fileno(),))
    try:
        return child.wait(timeout=timeout)
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


INPUTS = ("Assets", "Packages", "ProjectSettings")
API = {"StandaloneOSX": "Metal", "StandaloneWindows64": "Direct3D11"}
VIEWS = ("Water", "Particles", "Density", "Speed", "Neighbors", "Grid", "Depth", "Thickness", "Normals")


def source_snapshot():
    head = package.resolve_commit("HEAD")
    tree = package.git("ls-tree", "-rz", head, "--", *INPUTS)
    committed = {}
    for record in tree.split(b"\0")[:-1]:
        metadata, name = record.split(b"\t", 1)
        mode, _, oid = metadata.split()
        committed[os.fsdecode(name)] = (mode, oid)

    # Walk the filesystem itself: index flags and ignore rules can hide real Unity inputs.
    # All versioned project input types are pinned to LF or are binary. Compare raw blobs
    # without Git clean filters, which can normalize a changed file back to the same blob.
    actual, working = {}, {}
    bad_links = set()
    pending = [ROOT / folder for folder in INPUTS if os.path.lexists(ROOT / folder)]
    git_hash = hashlib.sha1 if len(head) == 40 else hashlib.sha256
    while pending:
        path = pending.pop()
        name = path.relative_to(ROOT).as_posix()
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            pending.extend(path.iterdir())
            continue
        if stat.S_ISLNK(mode):
            dest = os.readlink(path)
            data, git_mode = os.fsencode(dest), b"120000"
            working[name] = ["link", dest]
            try:
                target = path.resolve(strict=True).relative_to(ROOT).as_posix()
                if committed.get(target, (None, None))[0] not in (b"100644", b"100755"):
                    bad_links.add(name)
            except (OSError, RuntimeError, ValueError):
                bad_links.add(name)
        elif stat.S_ISREG(mode):
            if name not in committed and (name == "ProjectSettings/PackageManager.policy" or path.name == ".DS_Store"):
                continue
            data = path.read_bytes()
            git_mode = b"100755" if mode & stat.S_IXUSR else b"100644"
            # Windows filesystems do not store the POSIX executable bit. The actual file
            # must still be a regular file with the exact candidate bytes.
            if os.name == "nt" and name in committed and committed[name][0] in (b"100644", b"100755"):
                git_mode = committed[name][0]
            working[name] = [mode & 0o111, hashlib.sha256(data).hexdigest()]
        else:
            working[name] = ["unsupported", mode]
            actual[name] = (b"unsupported", b"")
            continue
        oid = git_hash(f"blob {len(data)}\0".encode() + data).hexdigest().encode()
        actual[name] = (git_mode, oid)
    mismatches = {name for name in committed.keys() | actual.keys() if committed.get(name) != actual.get(name)}
    return {
        "sha": head,
        "inputDigest": hashlib.sha256(tree).hexdigest(),
        "workingInputDigest": package.payload_digest(working),
        "mismatchedPaths": sorted(mismatches | bad_links),
        "status": os.fsdecode(package.git("status", "--porcelain", "--untracked-files=all", "--", *INPUTS)).splitlines(),
    }


def check_evidence(output, job, request):
    result = json.loads((output / "complete.json").read_text(encoding="utf-8-sig"))
    build = request["source"] if job == "editor-images" else request["build"]
    fields = {"sha": build["sha"], "inputDigest": build["inputDigest"], "editor": build["editor"],
              "runId": request["runId"], "environment": "Editor" if job == "editor-images" else "Player"}
    if job != "editor-images":
        fields.update(target=build["target"], configuration=build["configuration"], api=API[build["target"]])
    if any(result.get(key) != value for key, value in fields.items()) or not result.get("device") or result.get("api") in (None, "", "Null"):
        raise ValueError("Completion differs from the requested source, device or invocation")
    log = output / "unity.log"
    if ("FluidLab invocation " + request["runId"]) not in log.read_text(encoding="utf-8-sig", errors="replace"):
        raise ValueError("Unity log lacks the current invocation ID")
    names = ["complete.json", "unity.log"]
    if job == "bench":
        for number in range(1, 4):
            name = f"round-{number}.json"
            raw = json.loads((output / name).read_text(encoding="utf-8-sig"))
            if (raw.get("build") != build or raw.get("runId") != request["runId"] or
                    raw.get("round") != number or raw.get("particles") != request["particles"] or
                    raw.get("api") != fields["api"] or raw.get("development") is not False):
                raise ValueError(f"Benchmark round identity or workload mismatch: {name}")
            names.append(name)
    else:
        names.extend(["compute.json", "simulation.json", "surface.txt"])
        captures = ["DamBreak-Water", "Stir-Water", *("Inspect-" + view for view in VIEWS)]
        resize = {}
        if job == "validate":
            simulation = json.loads((output / "simulation.json").read_text(encoding="utf-8-sig"))
            if request.get("particles") != 4096 or simulation.get("stabilityParticles") != 4096:
                raise ValueError("Player validation requires a measured 4096-particle stability run")
            state = json.loads((output / "resize-water.json").read_text(encoding="utf-8-sig"))
            if (state.get("view") != "Water" or state.get("tick", -1) < 0 or
                (state["beforeWidth"], state["beforeHeight"]) != (1280, 720) or
                (state["afterWidth"], state["afterHeight"]) != (961, 573)):
                raise ValueError("Expected a paused Water view at both requested window sizes")
            names.append("resize-water.json")
            captures.extend(["Inspect-controls", "Resize-before", "Resize"])
            resize = {"Resize-before": (1280, 720), "Resize": (961, 573)}
        for capture in captures:
            name = capture + ".png"
            with (output / name).open("rb") as stream:
                header = stream.read(24)
            if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR":
                raise ValueError(f"Invalid PNG header: {name}")
            dimensions = struct.unpack(">II", header[16:24])
            if min(dimensions) <= 0 or (capture in resize and dimensions != resize[capture]):
                raise ValueError(f"Unexpected image dimensions: {name} {dimensions}")
            names.append(name)
    fingerprints = {}
    for name in names:
        path = output / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ValueError(f"Missing current evidence file: {name}")
        fingerprints[name] = package.digest(path)
    if job != "bench":
        captures = {name: sha for name, sha in fingerprints.items() if name.endswith(".png")}
        recorded = result["captures"]
        if (len(recorded) != len(captures) or
                {item["name"]: item["sha256"] for item in recorded} != captures):
            raise ValueError("Screenshots differ from the bytes recorded by this capture invocation")
    return fingerprints


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("job", choices=["import", "init", "force-rebuild", "edit-tests", "play-tests", "editor-images", "editor", "build", "validate", "bench"])
    p.add_argument("--editor", default=os.environ.get("UNITY_EDITOR", str(DEFAULT_EDITOR)))
    p.add_argument("--target", choices=["StandaloneOSX", "StandaloneWindows64"], default="StandaloneOSX")
    p.add_argument("--expected-sha", default="HEAD", help="candidate commit to verify (defaults to current HEAD)")
    p.add_argument("--player", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--count", choices=[4096, 16384, 32768], type=int, default=4096)
    p.add_argument("--wait", type=int, default=120)
    p.add_argument("--timeout", type=int, help="Seconds; interactive Editor defaults to unlimited")
    args = p.parse_args()
    if args.job == "validate" and args.count != 4096:
        p.error("Player validation uses 4096 particles. Other particle tiers are supported by bench.")
    OUT.mkdir(exist_ok=True)
    env = os.environ.copy()
    for key in ("FLUIDLAB_SHA", "FLUIDLAB_DIGEST", "FLUIDLAB_EDITOR_CAPTURE"):
        env.pop(key, None)
    output = (args.out or OUT / args.job / args.target).resolve()
    if args.out is None and args.job != "build":
        output /= "run-" + str(time.time_ns())
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        p.error("This evidence directory already contains data. Use a fresh --out or the default timestamped directory.")
    log = output / "unity.log"
    env["FLUIDLAB_OUTPUT"] = str(output)
    player_job = args.job in ("validate", "bench")
    expected = package.resolve_commit(args.expected_sha)
    if player_job:
        if args.player is None or not args.player.is_file():
            p.error("--player must point to the executable inside a complete Player")
        argv = [args.player.resolve(), "-fluidlab", args.job, "-fluid-out", output,
                "-fluid-count", str(args.count), "-screen-width", "1280", "-screen-height", "720",
                "-screen-fullscreen", "0", "-logFile", log]
        # macOS rounds odd drawable sizes to whole Cocoa points at 2x. Unity reads this
        # NSNumber from standardUserDefaults. NSArgumentDomain lasts only for this child;
        # Unity's own -screen-retina-ready switch writes the user's persistent preference.
        if args.job == "validate" and args.target == "StandaloneOSX":
            argv += ["-Screenmanager Is Retina Ready", "<integer>0</integer>"]
    else:
        if not Path(args.editor).is_file():
            p.error(f"Missing Editor {VERSION}: {args.editor}")
        argv = [args.editor, "-projectPath", ROOT, "-buildTarget", args.target, "-logFile", log]
        if args.job != "editor":
            argv += ["-batchmode"]
        if args.job in ("edit-tests", "play-tests"):
            argv += ["-runTests", "-testPlatform", "EditMode" if args.job == "edit-tests" else "PlayMode",
                     "-testResults", output / "tests.xml"]
        elif args.job == "import":
            argv += ["-quit"]
        elif args.job != "editor":
            method = {"init": "Initialize", "force-rebuild": "ForceRebuild", "build": "Build", "editor-images": "CaptureEditor"}[args.job]
            argv += ["-executeMethod", "FluidLab.Editor.LabProject." + method]
            if args.job != "editor-images":
                argv += ["-quit"]
        if args.job not in ("init", "edit-tests", "build") and sys.platform == "darwin":
            argv += ["-force-metal"]
    # Acquire GPU lease for imports/builds too, keeping heavy work outside performance runs.
    def stop(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    with lease(LOCK, args.wait) as lock_handle:
        project_lock = ROOT / "Temp/UnityLockfile"
        if args.job not in ("validate","bench") and sys.platform == "darwin" and project_lock.exists():
            # Unity can leave this inode after license failure. Check open handles and let
            # the Editor do its own atomic project admission. Never unlink its lock file.
            holder = subprocess.run(["/usr/sbin/lsof", "-t", str(project_lock)], capture_output=True)
            if holder.stdout.strip():
                p.error("A process has the project open. Close its owning Editor normally and retry.")
        results = output / "tests.xml"
        timeout = args.timeout if args.timeout is not None or args.job == "editor" else 1800
        if any(output.iterdir()):
            p.error(f"Evidence directory already in use: {output}")
        run_id = uuid.uuid4().hex
        env["FLUIDLAB_RUN_ID"] = run_id
        cwd = ROOT
        request = {"job": args.job, "runId": run_id}
        if player_job:
            cwd, build, payload = package.verify_player(args.player, args.target, expected)
            request.update(build=build, payloadSha256=payload, particles=args.count)
            if args.job == "validate" and args.target == "StandaloneOSX":
                request["screenRetinaReady"] = False
        else:
            before = source_snapshot()
            package.write_json(output / "inputs-before.json", before)
            if before["sha"] != expected:
                p.error(f"Editor checkout {before['sha']} differs from expected {expected}")
            if args.job in ("import", "edit-tests", "play-tests", "editor-images", "build") and (
                    before["status"] or before["mismatchedPaths"]):
                p.error(f"Frozen inputs contain uncommitted changes. Review inputs-before.json in {output}")
            if args.job in ("editor-images", "build") and package.git("status", "--porcelain", "--untracked-files=all").strip():
                p.error("Commit source and assets before stamping a build or an Editor capture")
            request["source"] = {"sha": expected, "inputDigest": before["inputDigest"], "editor": VERSION}
            if args.job in ("editor-images", "build"):
                env.update(FLUIDLAB_SHA=expected, FLUIDLAB_DIGEST=before["inputDigest"])
        request["cwd"] = str(cwd)
        package.write_json(output / "run-request.json", request)
        try:
            rc = run_child(argv, timeout, env, lock_handle, cwd=cwd)
            package.write_json(output / "process-result.json", {"exitCode": rc, "log": str(log), "runId": run_id})
        except (OSError, subprocess.TimeoutExpired, KeyboardInterrupt) as error:
            package.write_json(output / "process-result.json",
                               {"error": type(error).__name__, "detail": str(error), "log": str(log), "runId": run_id})
            raise
        finally:
            if not player_job:
                after = source_snapshot()
                package.write_json(output / "inputs-after.json", after)
        if not player_job and before != after and args.job not in ("init", "force-rebuild", "editor"):
            raise SystemExit(f"Unity exit {rc}; {log}. Frozen project inputs changed. Review retained differences and refreeze before retrying: {output}")
        if rc:
            raise SystemExit(f"Unity exit {rc}; {log}")
        if args.job == "build":
            if subprocess.check_output(["git","status","--porcelain","--untracked-files=all"],cwd=ROOT).strip():
                raise SystemExit("Unity changed project inputs during the build. Review, commit and rebuild before packaging.")
            # Burst places its symbol map next to the app. Keep it with the build evidence.
            symbols = output / "Player" / "FluidLab_BurstDebugInformation_DoNotShip"
            if symbols.is_dir():
                symbols.rename(output / symbols.name)
            subprocess.run([sys.executable, str(ROOT/"tools/package_player.py"), "stamp", "--target", args.target,
                            "--build-dir", str(output), "--expected-sha", env["FLUIDLAB_SHA"]], check=True)
        if args.job in ("edit-tests", "play-tests"):
            result = ET.parse(results).getroot()
            passed = {case.get("fullname") for case in result.iter("test-case") if case.get("result")=="Passed"}
            if result.get("result") != "Passed" or not TESTS[args.job].issubset(passed):
                raise SystemExit(f"No passing test run: {results}")
        if args.job in ("validate","bench","editor-images"):
            hashes = check_evidence(output, args.job, request)
            if player_job and package.verify_player(args.player, args.target, expected)[2] != request["payloadSha256"]:
                raise ValueError("Player payload changed during validation")
            package.write_json(output / "evidence-receipt.json", {"request": request, "filesSha256": hashes})
    print(f"Process exit 0; evidence directory {output}")


if __name__ == "__main__":
    main()
