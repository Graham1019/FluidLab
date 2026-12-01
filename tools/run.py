"""Single owner of local Unity invocations and the shared graphics lease."""
import argparse
import hashlib
from contextlib import contextmanager
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Artifacts"
VERSION = (ROOT / "ProjectSettings/ProjectVersion.txt").read_text().splitlines()[0].split()[1]
DEFAULT_EDITOR = Path("/Applications/Unity/Hub/Editor") / VERSION / "Unity.app/Contents/MacOS/Unity"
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


def run_child(argv, timeout, env, handle):
    print("Launching", argv[0], flush=True)
    child = subprocess.Popen([str(v) for v in argv], cwd=ROOT, env=env,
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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("job", choices=["init", "edit-tests", "play-tests", "editor-images", "editor", "build", "validate", "bench"])
    p.add_argument("--editor", default=os.environ.get("UNITY_EDITOR", str(DEFAULT_EDITOR)))
    p.add_argument("--target", choices=["StandaloneOSX", "StandaloneWindows64"], default="StandaloneOSX")
    p.add_argument("--player", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--count", choices=[4096, 16384, 32768], type=int, default=4096)
    p.add_argument("--wait", type=int, default=120)
    p.add_argument("--timeout", type=int, default=1800)
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)
    env = os.environ.copy()
    output = (args.out or OUT / args.job / args.target).resolve()
    output.mkdir(parents=True, exist_ok=True)
    log = output / "unity.log"
    env["FLUIDLAB_OUTPUT"] = str(output)
    if args.job in ("validate", "bench"):
        if args.player is None or not args.player.is_file():
            p.error("--player must point to the executable inside a complete Player")
        argv = [args.player.resolve(), "-fluidlab", args.job, "-fluid-out", output,
                "-fluid-count", str(args.count), "-screen-width", "1280", "-screen-height", "720",
                "-screen-fullscreen", "0", "-logFile", log]
    else:
        if not Path(args.editor).is_file():
            p.error(f"Missing Editor {VERSION}: {args.editor}")
        argv = [args.editor, "-projectPath", ROOT, "-buildTarget", args.target, "-logFile", log]
        if args.job != "editor":
            argv += ["-batchmode"]
        if args.job in ("edit-tests", "play-tests"):
            argv += ["-runTests", "-testPlatform", "EditMode" if args.job == "edit-tests" else "PlayMode",
                     "-testResults", output / "tests.xml"]
        elif args.job != "editor":
            method = {"init": "Initialize", "build": "Build", "editor-images": "CaptureEditor"}[args.job]
            argv += ["-executeMethod", "FluidLab.Editor.LabProject." + method]
            if args.job != "editor-images":
                argv += ["-quit"]
        if args.job == "build":
            status = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=all"], cwd=ROOT)
            if status.strip():
                p.error("Commit source and assets before stamping a build")
            env["FLUIDLAB_DIGEST"] = hashlib.sha256(subprocess.check_output(
                ["git", "ls-tree", "-rz", "HEAD", "--", "Assets", "Packages", "ProjectSettings"], cwd=ROOT)).hexdigest()
            env["FLUIDLAB_SHA"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT,text=True).strip()
        if args.job not in ("init", "edit-tests", "build") and sys.platform == "darwin":
            argv += ["-force-metal"]
    # Acquire GPU lease for imports/builds too, keeping heavy work outside performance runs.
    def stop(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    with lease(LOCK, args.wait) as lock_handle:
        if args.job not in ("validate", "bench") and (ROOT / "Temp/UnityLockfile").exists():
            p.error("Unity project has a lock file. Close its owning Editor normally and retry.")
        if args.job in ("edit-tests", "play-tests"):
            results = output / "tests.xml"
            if results.exists():
                results.unlink()
        if args.job in ("validate", "bench", "editor-images"):
            success = output / "complete.json"
            if success.exists():
                success.unlink()
        rc = run_child(argv, args.timeout, env, lock_handle)
        if rc:
            raise SystemExit(f"Unity exit {rc}; {log}")
        if args.job == "build":
            if subprocess.check_output(["git","status","--porcelain","--untracked-files=all"],cwd=ROOT).strip():
                raise SystemExit("Unity changed project inputs during the build. Review, commit and rebuild before packaging.")
            subprocess.run([sys.executable, str(ROOT/"tools/package_player.py"), "stamp", "--target", args.target,
                            "--build-dir", str(output), "--expected-sha", env["FLUIDLAB_SHA"]], check=True)
        if args.job in ("edit-tests", "play-tests"):
            result = ET.parse(results).getroot()
            if result.get("result") != "Passed" or int(result.get("passed", "0")) < 1:
                raise SystemExit(f"No passing test run: {results}")
        if args.job in ("validate", "bench", "editor-images") and not success.is_file():
            raise SystemExit(f"Missing completion evidence: {success}")
    print(f"Process exit 0; evidence directory {output}")


if __name__ == "__main__":
    main()
