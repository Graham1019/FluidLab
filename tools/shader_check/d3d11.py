"""Compile each Unity compute entry point to D3D11 cs_5_0 bytecode on Windows."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SHADERS = ROOT / "Assets/Resources/FluidLab/Simulation"


def windows_compiler():
    location = shutil.which("fxc.exe")
    if location:
        return Path(location)
    kits = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/bin"
    compilers = sorted(kits.glob("10.*/x64/fxc.exe"),
                       key=lambda file: tuple(int(n) for n in file.parents[1].name.split(".")))
    if not compilers:
        raise FileNotFoundError("The Windows SDK x64 fxc.exe compiler is required")
    return compilers[-1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("The Windows SDK compiler runs on Windows")
    compiler = windows_compiler()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    inputs = sorted([*SHADERS.glob("*.compute"), *SHADERS.glob("*.hlsl")])
    hashes = {}
    for file in inputs:
        name = file.relative_to(ROOT).as_posix()
        blob = subprocess.check_output(["git", "show", commit + ":" + name], cwd=ROOT)
        hashes[name] = digest(file)
        if hashlib.sha256(blob).hexdigest() != hashes[name]:
            raise ValueError(f"Compile input differs from {commit}: {name}")
    kernels = []
    with tempfile.TemporaryDirectory(prefix="fluidlab-d3d11-") as tmp:
        output = Path(tmp) / "kernel.dxbc"
        for file in SHADERS.glob("*.compute"):
            entries = re.findall(r"^#pragma\s+kernel\s+(\w+)", file.read_text(), re.M)
            if not entries:
                raise ValueError("No compute entry point in " + file.name)
            for entry in entries:
                subprocess.run([compiler, "/nologo", "/T", "cs_5_0", "/D","SHADER_API_D3D11=1",
                                      "/E",entry,"/I",file.parent,"/Fo",output,file], check=True,
                                     cwd=file.parent, stdout=subprocess.PIPE)
                bytecode = output.read_bytes()
                if bytecode[:4] != b"DXBC":
                    raise ValueError("Missing DXBC header for " + entry)
                kernels.append(dict(source=file.name, entry=entry, bytecode_bytes=len(bytecode),
                                    bytecode_sha256=hashlib.sha256(bytecode).hexdigest()))
                print(f"{file.name} {entry} cs_5_0: {len(bytecode)} bytes", flush=True)
    if not kernels:
        raise ValueError("No compute kernels discovered")
    args.report.write_text(json.dumps(dict(scope="Windows SDK offline D3D11 compute compilation.",
                         windows=platform.platform(),source_commit=commit,source_sha256=hashes,
                         compiler=str(compiler),compiler_sha256=digest(compiler),target="cs_5_0",
                         kernels=kernels), indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
