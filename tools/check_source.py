"""Check committed Unity asset identities and known cross-language contracts."""
from check_evidence import check
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
tracked = set(files)
guids = set()
for name in sorted(tracked):
    if not name.startswith("Assets/"):
        continue
    p = ROOT / name
    if name.endswith(".meta"):
        guid = re.search(r"^guid: ([0-9a-f]{32})$", p.read_text(), re.M)
        assert guid and guid[1] not in guids, name
        guids.add(guid[1])
        assert (ROOT / name[:-5]).exists(), name
    else:
        assert name + ".meta" in tracked, name
        for parent in p.relative_to(ROOT).parents:
            if parent.as_posix() in (".", "Assets"):
                break
            assert parent.as_posix() + ".meta" in tracked, parent
assert not any(s.startswith(("Builds/", "Library/", "Artifacts/", "Temp/")) for s in files)
probe = (ROOT / "Assets/Resources/FluidLab/Simulation/Probe.compute").read_text()
assert "uint4" in probe and "numthreads" in probe
if "reference/fixtures/pbf.json" in tracked:
    assert (ROOT/"reference/fixtures/pbf.json").read_bytes() == (ROOT/"Assets/Resources/FluidLab/Simulation/ReferenceFixture.json").read_bytes()
if "Packages/packages-lock.json" in tracked:
    deps = json.loads((ROOT/"Packages/manifest.json").read_text())["dependencies"]
    lock = json.loads((ROOT/"Packages/packages-lock.json").read_text())["dependencies"]
    for name, version in deps.items():
        assert lock[name]["version"] == version and lock[name]["depth"] == 0
    for name, item in lock.items():
        assert set(item["dependencies"]).issubset(lock), name
print(f"Passed: {len(guids)} unique tracked Unity GUIDs, asset coverage, probe layout and available dependency contracts")

check()
