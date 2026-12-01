"""Stamp a fresh Player, package its verified payload and test an extraction outside the checkout."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import time
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("StandaloneOSX", "StandaloneWindows64")
LICENSES = ("ASSET_LICENSES.md", "DEPENDENCIES.md")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2)+"\n", encoding="utf-8")


def inventory(directory):
    rows = {}
    for p in sorted(directory.rglob("*")):
        rel = p.relative_to(directory).as_posix()
        if p.is_symlink():
            dest = os.readlink(p)
            if Path(dest).is_absolute() or not p.resolve(strict=True).is_relative_to(directory.resolve()):
                raise ValueError(f"Nonportable symbolic link {rel} -> {dest}")
            rows[rel] = {"link": dest}
        elif p.is_file():
            rows[rel] = {"size": p.stat().st_size, "sha256": digest(p)}
            if os.name != "nt":
                rows[rel]["execute"] = stat.S_IMODE(p.stat().st_mode) & 0o111
        elif not p.is_dir():
            raise ValueError(f"Unsupported package member {p}")
    return rows


def executable(player, target):
    if target == "StandaloneOSX":
        contents = player / "FluidLab.app/Contents"
        with (contents/"Info.plist").open("rb") as stream:
            name = plistlib.load(stream)["CFBundleExecutable"]
        if Path(name).name != name:
            raise ValueError("Malformed CFBundleExecutable")
        path = contents / "MacOS" / name
        if not os.access(path, os.X_OK):
            raise ValueError(f"Missing executable permission on {path}")
        arch = subprocess.check_output(["/usr/bin/lipo", "-archs", path], text=True).split()
        if arch != ["arm64"]:
            raise ValueError(f"Expected arm64 Mach-O, found {arch}")
        return path, contents / "Resources/Data"

    path = player / "FluidLab.exe"
    with path.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise ValueError("Expected Windows executable")
        stream.seek(0x3c)
        header, = struct.unpack("<I", stream.read(4))
        stream.seek(header)
        if stream.read(6) != b"PE\0\0\x64\x86":
            raise ValueError("Expected an x86-64 PE header")
    if not (player/"UnityPlayer.dll").is_file():
        raise ValueError("Missing UnityPlayer.dll")
    return path, player / "FluidLab_Data"


def check_build(folder, target, expected):
    metadata = json.loads((folder/"build-info.json").read_text(encoding="utf-8-sig"))
    source_digest = hashlib.sha256(git("ls-tree", "-rz", expected, "--", "Assets", "Packages", "ProjectSettings")).hexdigest()
    version = git("show", expected+":ProjectSettings/ProjectVersion.txt").decode().splitlines()[0].split()[1]
    manifest = json.loads(git("show", expected+":Packages/manifest.json"))
    fields = {"sha": expected, "configuration": "Release", "target": target, "editor": version,
              "urp": manifest["dependencies"]["com.unity.render-pipelines.universal"], "inputDigest": source_digest}
    for key, value in fields.items():
        if metadata.get(key) != value:
            raise ValueError(f"Build stamp mismatch {key}, expected {value}, found {metadata.get(key)!r}")
    _, data = executable(folder/"Player", target)
    embedded = json.loads((data/"StreamingAssets/build-info.json").read_text(encoding="utf-8-sig"))
    if embedded != metadata:
        raise ValueError("Embedded build stamp differs from the build receipt")
    if not any((data/name).is_file() for name in ("globalgamemanagers", "data.unity3d")):
        raise ValueError("Player data payload is incomplete")
    return metadata


def copy_licenses(staged, expected):
    destination = staged / "Licenses"
    destination.mkdir()
    for name in LICENSES:
        (destination / name).write_bytes(git("show", expected + ":docs/" + name))
    listing = git("ls-tree", "-r", "-z", "--name-only", expected, "--", "docs/licenses")
    names = [entry.decode("utf-8") for entry in listing.split(b"\0") if entry]
    if not names:
        raise ValueError("No third-party notices found in docs/licenses at build commit")
    for name in names:
        child = Path(name).relative_to("docs/licenses")
        target = destination / "notices" / child
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(git("show", expected + ":" + name))


def archive_tree(staged, destination, target):
    if target == "StandaloneOSX":
        # ditto roundtrips bundle structure, executable bits, resource forks and signing metadata.
        subprocess.run(["/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", staged, destination], check=True)
    else:
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for path in sorted(staged.rglob("*")):
                if path.is_symlink():
                    raise ValueError(f"Unexpected Windows Player symbolic link {path}")
                archive.write(path, path.relative_to(staged.parent).as_posix())


def extract(archive, directory, target):
    if target == "StandaloneOSX":
        subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, directory], check=True)
    else:
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(directory)
            # Cross-build ZIPs also roundtrip on Unix during inspection.
            if os.name != "nt":
                for item in bundle.infolist():
                    mode = (item.external_attr >> 16) & 0o777
                    if mode:
                        (directory/item.filename).chmod(mode)


def native(target):
    return ((target == "StandaloneOSX" and sys.platform=="darwin" and platform.machine()=="arm64") or
            (target == "StandaloneWindows64" and sys.platform=="win32" and platform.machine().upper() in ("AMD64","X86_64")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stamp", "package"))
    parser.add_argument("--target", required=True, choices=TARGETS)
    parser.add_argument("--build-dir", type=Path, help="target build directory containing Player and build-info.json")
    parser.add_argument("--expected-sha", default="HEAD", help="commit used by the build")
    parser.add_argument("--validate-moved", action="store_true", help="run the native relocated ordinary Player validation under the shared lock")
    args = parser.parse_args()
    expected = git("rev-parse", "--verify", args.expected_sha+"^{commit}").decode().strip()
    folder = (args.build_dir or ROOT / "Artifacts/build" / args.target).resolve()
    metadata = check_build(folder, args.target, expected)
    receipt = folder/"build-content.json"
    source = inventory(folder/"Player")
    if args.action=="stamp":
        write_json(receipt, {"build": metadata, "files": source})
        print(f"Recorded {len(source)} Player entries at {receipt}")
        return
    saved = json.loads(receipt.read_text(encoding="utf-8"))
    if saved != {"build":metadata, "files":source}:
        raise ValueError("On-disk Player differs from the fresh build inventory")
    if args.validate_moved and not native(args.target):
        raise ValueError("Relocated runtime validation requires a matching host")
    if Path(tempfile.gettempdir()).resolve().is_relative_to(ROOT):
        raise ValueError("Select an external temporary directory with TMPDIR/TEMP before packaging")
    label = f"FluidLab-{args.target}-{expected[:12]}"
    output = ROOT / "Artifacts/packages"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="FluidLab 打包 ") as temp, tempfile.TemporaryDirectory(dir=output) as publishing:
        staged = Path(temp)/"stage"/label
        staged.mkdir(parents=True)
        # ditto avoids dropping extended attributes inside signed macOS application bundles.
        if args.target=="StandaloneOSX":
            subprocess.run(["/usr/bin/ditto", folder/"Player", staged/"Player"], check=True)
        else:
            shutil.copytree(folder/"Player", staged/"Player", symlinks=True)
        copy_licenses(staged, expected)
        shutil.copy2(folder/"build-info.json", staged/"build-info.json")
        items = inventory(staged)
        write_json(staged/"manifest.json", {"build":metadata, "files":items})
        archive = Path(publishing)/(label+".zip")
        archive_tree(staged, archive, args.target)
        moved = Path(temp)/"移动 验证"
        moved.mkdir()
        extract(archive, moved, args.target)
        unpacked = moved/label
        actual = inventory(unpacked)
        actual.pop("manifest.json")
        unpacked_manifest = json.loads((unpacked/"manifest.json").read_text(encoding="utf-8"))
        if actual != items or unpacked_manifest != {"build":metadata, "files":items} or inventory(unpacked/"Player") != source:
            raise ValueError("Relocated Player inventory differs from build or package manifest")
        check_build(unpacked, args.target, expected)
        runtime = "not run"
        if args.validate_moved:
            player, _ = executable(unpacked/"Player", args.target)
            subprocess.run([sys.executable, ROOT/"tools/run.py", "validate", "--target", args.target,
                            "--player", player, "--out", output/(label+"-moved-validation-"+str(time.time_ns()))], check=True)
            runtime = "passed"
        checksum = digest(archive)
        name = f"{label}-{checksum[:12]}"
        report = {"archive":name+".zip", "sha256":checksum, "bytes":archive.stat().st_size, "build":metadata,
                  "verified_files":len(items), "relocation_path":str(unpacked), "relocation_runtime":runtime}
        sidecar = Path(publishing)/(name+".json")
        write_json(sidecar, report)
        os.replace(archive, output/report["archive"])
        os.replace(sidecar, output/sidecar.name)
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
