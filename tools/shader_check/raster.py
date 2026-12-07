"""Compile FluidLab's raster pass entry points against the exact Editor package includes on macOS.

Place dxcapi.h and WinAdapter.h from Microsoft's DXC v1.8.2505.1 in --dxc-headers.
The tiny launcher calls the public DXC 3 API. It never starts an Editor or GPU process.
"""
import argparse
import json
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/native_metal"))
from provenance import check_unchanged, digest, source_receipt

SOURCES = ROOT / "Assets/Resources/FluidLab"
PUBLIC_HEADERS = "https://github.com/microsoft/DirectXShaderCompiler/tree/v1.8.2505.1/include/dxc"


def compile_entries(directory, editor, headers):
    packages = editor / "Contents/Resources/PackageManager/BuiltInPackages"
    (directory / "Packages").symlink_to(packages, target_is_directory=True)
    launcher = directory / "compile-stage"
    library = editor / "Contents/Frameworks/libdxcompiler.dylib"
    subprocess.run(["xcrun","clang++","-std=c++14", "-I" + str(headers),
                    Path(__file__).with_name("dxc_stage.cpp"), "-o", launcher], check=True)
    with (editor / "Contents/Info.plist").open("rb") as f:
        version = plistlib.load(f)["CFBundleVersion"]
    package = json.loads((packages / "com.unity.render-pipelines.universal/package.json").read_text())
    required = (ROOT / "ProjectSettings/ProjectVersion.txt").read_text().splitlines()[0].split()[-1]
    urp = json.loads((ROOT / "Packages/manifest.json").read_text())["dependencies"][package["name"]]
    if version != required or package["version"] != urp:
        raise ValueError("Editor or URP does not match the project pins")
    report = {
        "scope": "Source-stage compilation with platform macros. D3D11 branch produces offline SM6 DXIL. "
                 "Metal branch produces Vulkan SPIR-V, validated and translated to MSL 2.3. "
                 "ShaderLab import, render-state integration, actual D3D11 bytecode and Metal execution are separate.",
        "editor": version, "urp": urp, "dxc_sha256": digest(library), "dxc_headers_source": PUBLIC_HEADERS,
        "dxc_headers_sha256": {p: digest(headers/p) for p in ("dxcapi.h", "WinAdapter.h")},
        "unsigned_dxil": True,
        "spirv_val": subprocess.check_output(["spirv-val", "--version"], text=True).splitlines()[0],
        "passes": [],
    }
    failures = []
    for shader in sorted(SOURCES.rglob("*.shader")):
        text = shader.read_text()
        includes = "\n".join(re.findall(r"HLSLINCLUDE(.*?)ENDHLSL", text, re.S))
        programs = re.findall(r"HLSLPROGRAM(.*?)ENDHLSL", text, re.S)
        for index, block in enumerate(programs):
            shader_target = re.search(r"#pragma\s+target\s+([0-9.]+)",block)
            target = round(float(shader_target.group(1))*10) if shader_target else 25
            source = directory / "pass.hlsl"
            source.write_text(includes + "\n" + block)
            for stage, model, stage_macro in (("vertex","vs","VERTEX"),("fragment","ps","FRAGMENT")):
                entry = re.search(r"#pragma\s+"+stage+r"\s+(\w+)", block).group(1)
                for api in ("D3D11", "METAL"):
                    output = directory / ("pass.spv" if api == "METAL" else "pass.dxil")
                    defines = ["SHADER_API_"+api+"=1","SHADER_STAGE_"+stage_macro+"=1","SHADER_TARGET="+str(target)]
                    flags = ["-T",model+"_6_0","-E",entry,"-I",str(directory),"-I",str(shader.parent),
                             *["-D"+item for item in defines]]
                    if api == "METAL":
                        flags += ["-spirv","-fspv-target-env=vulkan1.1","-fvk-use-dx-layout"]
                    command = [launcher,library,source,output,*flags]
                    run = subprocess.run(command,capture_output=True,text=True)
                    if run.returncode:
                        failures.append(f"{shader.name} pass {index} {entry} {api}:\n{run.stderr.strip()}")
                        continue
                    if api == "METAL":
                        subprocess.run(["spirv-val","--target-env","vulkan1.1","--scalar-block-layout",output],check=True)
                        subprocess.run(["spirv-cross",output,"--msl","--msl-version","23000","--output",directory/"pass.metal"],
                                       check=True)
                    report["passes"].append({"shader":shader.name,"pass":index,"stage":stage,"entry":entry,
                                             "api_branch":api,"shader_target":target,"bytecode_bytes":output.stat().st_size,
                                             "sha256":digest(output)})
    if not report["passes"] and not failures:
        raise ValueError("No raster stages found")
    if failures:
        raise RuntimeError("\n".join(failures))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor",type=Path,required=True)
    parser.add_argument("--dxc-headers",type=Path,required=True,help="Directory of public v1.8.2505.1 DXC API headers")
    parser.add_argument("--report",type=Path)
    args = parser.parse_args()
    if args.report:
        inputs = [p for p in SOURCES.rglob("*") if p.suffix in {".shader",".hlsl"} and "Simulation" not in p.parts]
        inputs += [Path(__file__).resolve(), Path(__file__).with_name("dxc_stage.cpp"), ROOT/"tools/native_metal/provenance.py",
                   ROOT/"ProjectSettings/ProjectVersion.txt", ROOT/"Packages/manifest.json"]
        receipt = source_receipt(inputs)
    with tempfile.TemporaryDirectory(prefix="fluidlab-dxc-") as tmp:
        report = compile_entries(Path(tmp),args.editor.resolve(),args.dxc_headers.resolve())
    if args.report:
        check_unchanged(receipt)
        report.update(receipt)
        args.report.write_text(json.dumps(report,indent=2)+"\n")
    print(f"Compiled {len(report['passes'])} raster-stage/platform combinations")

if __name__ == "__main__":
    main()
