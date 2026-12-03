"""Offline FluidLab C# compile using the pinned macOS editor's public managed assemblies.

This invokes Roslyn with the project's assembly definitions, without starting Unity.
It does not perform asset import, shader import, tests or a Player build.
"""
import argparse
import json
from pathlib import Path
import plistlib
import subprocess
import tempfile

from native_metal.provenance import check_unchanged, source_receipt

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "Assets"
RSP_DEFINES = ["UNITY_6000_3_OR_NEWER", "UNITY_6000_0_OR_NEWER", "UNITY_STANDALONE"]
SCOPES = {
    "macos-player-api": ["UNITY_STANDALONE_OSX"],
    "windows-player-api": ["UNITY_STANDALONE_WIN"],
    "macos-editor-api": ["UNITY_EDITOR", "UNITY_EDITOR_OSX", "UNITY_STANDALONE_OSX", "UNITY_INCLUDE_TESTS"],
}


def assemblies():
    """Assign each C# file to its nearest enclosing asmdef."""
    units = {}
    roots = {}
    for path in sorted(ASSETS.rglob("*.asmdef")):
        data = json.loads(path.read_text())
        units[data["name"]] = {"definition": data, "path": path, "sources": []}
        roots[path.parent] = data["name"]
    for path in sorted(ASSETS.rglob("*.cs")):
        owner = next((roots[parent] for parent in path.parents if parent in roots), None)
        if not owner:
            raise ValueError(f"Missing assembly definition for {path}")
        units[owner]["sources"].append(path)
    return units


def compile_scope(output, environment, mode, units):
    editor = mode == "macos-editor-api"
    modules = environment["modules"]
    refs = list(environment["framework"])
    refs += list(modules.glob("UnityEngine*.dll"))
    if editor:
        refs += list(modules.glob("UnityEditor*.dll"))
    defines = RSP_DEFINES + SCOPES[mode]
    local = {}
    remaining = {}
    records = []
    for name, unit in units.items():
        definition = unit["definition"]
        if not editor and ("Editor" in definition.get("includePlatforms", [])
                           or "TestAssemblies" in definition.get("optionalUnityReferences", [])):
            continue
        if unit["sources"]:
            remaining[name] = unit
    while remaining:
        for name, unit in list(remaining.items()):
            definition = unit["definition"]
            deps = definition.get("references", [])
            if any(dep in remaining for dep in deps):
                continue
            references = refs.copy()
            for dep in deps:
                references.append(local[dep] if dep in local else environment["packages"] / (dep + ".dll"))
            if "TestAssemblies" in definition.get("optionalUnityReferences", []):
                references += [environment["nunit"]]
                references += [environment["packages"] / (test + ".dll") for test in
                               ("UnityEngine.TestRunner", "UnityEditor.TestRunner")]
            artifact = output / (name + ".dll")
            args = ["-nologo", "-noconfig", "-nostdlib+", "-target:library", "-langversion:9.0",
                    "-deterministic+", "-define:" + ";".join(defines), "-out:" + str(artifact)]
            args += ["-reference:" + str(ref) for ref in references]
            args += [str(src.relative_to(ROOT)) for src in unit["sources"]]
            run = subprocess.run([*environment["compiler"], *args], cwd=ROOT, text=True,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
            diagnostics = run.stdout.strip().replace(str(ROOT) + "/", "")
            if diagnostics:
                print(diagnostics, flush=True)
            if run.returncode:
                raise SystemExit(f"{mode} {name}: Roslyn exited {run.returncode}")
            records.append({"assembly": name, "files": len(unit["sources"]), "compiler_exit": run.returncode,
                            "diagnostics": diagnostics.splitlines()})
            local[name] = artifact
            del remaining[name]
            break
        else:
            raise ValueError(f"Cyclic assembly references: {list(remaining)}")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", type=Path, required=True, help="Installed Unity.app or its extracted official bundle")
    parser.add_argument("--report", type=Path, help="Write reproducible compile evidence JSON")
    args = parser.parse_args()
    contents = args.editor.resolve() / "Contents"
    resources = contents / "Resources"
    scripting = resources / "Scripting"
    with (contents / "Info.plist").open("rb") as stream:
        editor = plistlib.load(stream)["CFBundleVersion"]
    project = (ROOT / "ProjectSettings/ProjectVersion.txt").read_text().splitlines()[0].split()[-1]
    if editor != project:
        raise ValueError(f"Editor mismatch: {editor} / project {project}")
    pm = resources / "PackageManager"
    package = json.loads((pm / "BuiltInPackages/com.unity.render-pipelines.universal/package.json").read_text())
    lock = json.loads((ROOT / "Packages/manifest.json").read_text())["dependencies"]
    if package["version"] != lock[package["name"]]:
        raise ValueError("URP package mismatch")
    templates = list((pm / "ProjectTemplates/libcache").glob("com.unity.template.3d-cross-platform-*/ScriptAssemblies"))
    if len(templates) != 1:
        raise ValueError("Expected one bundled 3D URP template cache")
    environment = {
        "compiler": [str(scripting / "NetCoreRuntime/dotnet"), str(scripting / "DotNetSdkRoslyn/csc.dll")],
        "framework": [scripting / "NetStandard/ref/2.1.0/netstandard.dll",
                      *sorted((scripting / "NetStandard/compat/2.1.0/shims/netfx").glob("*.dll")),
                      *sorted((scripting / "NetStandard/compat/2.1.0/shims/netstandard").glob("*.dll"))],
        "modules": scripting / "Managed/UnityEngine", "packages": templates[0],
        "nunit": pm / "BuiltInPackages/com.unity.ext.nunit/net40/unity-custom/nunit.framework.dll",
    }
    units = assemblies()
    inputs = sorted({file for unit in units.values() for file in [unit["path"], *unit["sources"]]})
    inputs += [Path(__file__).resolve(), ROOT/"tools/native_metal/provenance.py",
               ROOT/"Packages/manifest.json", ROOT/"ProjectSettings/ProjectVersion.txt"]
    receipt = source_receipt(inputs) if args.report else {}
    report = {"scope": "Offline Roslyn type check, editor reference modules and bundled URP template assemblies",
              "editor": editor, "urp": package["version"], "template": templates[0].parent.name,
              "compiler": subprocess.check_output([*environment["compiler"], "-version"], text=True).strip(),
              "scopes": {}}
    with tempfile.TemporaryDirectory(prefix="fluidlab-roslyn-") as tmp:
        for mode in SCOPES:
            directory = Path(tmp) / mode
            directory.mkdir()
            records = compile_scope(directory, environment, mode, units)
            report["scopes"][mode] = records
            print(mode, ", ".join(f"{r['assembly']} ({r['files']})" for r in records), flush=True)
    if args.report:
        check_unchanged(receipt)
        report.update(receipt)
        args.report.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
