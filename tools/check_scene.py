"""Verify just the serialized scene, URP chain, build targets and UPM closure used by FluidLab."""
from collections import deque
import json
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "Assets/FluidLab"
SETTINGS = ASSETS / "Settings"
PROJECT = ROOT / "ProjectSettings"
# MonoScript identities from the pinned Editor's built-in com.unity.render-pipelines.universal.
CAM_DATA = "a79441f348de89743a2939f4d699eac1"
RENDERER_DATA = "de640fe3d0db1804a85f9fc8f5cadab6"
PIPELINE_ASSET = "bf2edee5c58d82540a51f03df9d42094"
GLOBAL_SETTINGS = "2ec995e51a6e251468d2a3fd8a686257"


def require(condition, label):
    if not condition:
        raise ValueError(label)


def single(values, label):
    values = list(values)
    require(len(values) == 1, f"Expected one {label}, found {len(values)}")
    return values[0]


def text(path):
    return path.read_text(encoding="utf-8-sig")


def guid(path):
    require(path.is_file(), f"Missing asset {path}")
    return single(re.findall(r"^guid: ([0-9a-f]{32})$", text(Path(str(path)+".meta")), re.M), path.name+" GUID")


def documents(path):
    body = text(path)
    headings = list(re.finditer(r"^--- !u!(\d+) &(-?\d+)\s*$", body, re.M))
    parts = {}
    for i, match in enumerate(headings):
        key = int(match[2])
        require(key not in parts, f"Duplicate Unity object ID {key} in {path}")
        end = headings[i+1].start() if i+1<len(headings) else len(body)
        parts[key] = (int(match[1]), body[match.end():end])
    return parts


def value(body, key):
    return single(re.findall(r"^ *"+re.escape(key)+r":[ \t]*([^\r\n]*)$",body,re.M), key).strip()


def field_refs(body, key):
    # References in Unity inline mappings can wrap just before their type field.
    match = re.search(r"^ *"+re.escape(key)+r":[ \t]*\{([^{}]*)\}", body, re.M)
    if not match:
        raise ValueError("Missing Unity object reference "+key)
    return match[1]


def asset_ref(body, key, expected):
    ref = field_refs(body, key)
    require(re.search(r"\bguid: "+expected+r"\b", ref) is not None, f"{key} points to the wrong GUID")


def local_id(body, field):
    return int(single(re.findall(r"fileID: (-?\d+)", field_refs(body,field)),field))


def check_scene():
    path = ASSETS / "Scenes/FluidLab.unity"
    build = text(PROJECT/"EditorBuildSettings.asset")
    scenes = re.findall(r"^ *- enabled: 1\n *path: ([^\n]+)\n *guid: (\w+)$",build,re.M)
    require(scenes == [(path.relative_to(ROOT).as_posix(), guid(path))], "Expected only the FluidLab scene enabled for Player build")
    objects = documents(path)
    objects_by_component = {}
    for game_id, (kind, body) in objects.items():
        if kind != 1:
            continue
        for item in re.findall(r"^ *- component: \{fileID: (-?\d+)\}$", body, re.M):
            component = int(item)
            require(component in objects and component not in objects_by_component,
                    f"Missing or multiply attached component {component}")
            require(local_id(objects[component][1],"m_GameObject") == game_id, f"Broken component owner {component}")
            objects_by_component[component] = game_id

    def instance(script):
        matches = [(key, body) for key,(kind,body) in objects.items()
                   if kind == 114 and script in field_refs(body,"m_Script")]
        key, record = single(matches, "component "+script)
        require(key in objects_by_component and value(record,"m_Enabled")=="1", "Detached or disabled scene component")
        owner = objects_by_component[key]
        require(value(objects[owner][1],"m_IsActive")=="1", "Inactive scene rig")
        return owner, record

    scripts = ("Simulation/SimulationDriver.cs","Lab/LabController.cs","Lab/LabVerification.cs")
    require(len({instance(guid(ASSETS/script))[0] for script in scripts})==1, "The controller and driver must share their rig")
    camera_id, camera = single(((i,b) for i,(k,b) in objects.items() if k==20),"perspective camera")
    owner, extra = instance(CAM_DATA)
    require(owner==objects_by_component.get(camera_id) and value(objects[owner][1],"m_TagString")=="MainCamera",
            "URP and main camera components must share a tagged game object")
    for field, setting in {"m_Enabled":"1","orthographic":"0","m_HDR":"1","m_TargetEye":"0",
                           "m_AllowMSAA":"0","m_AllowDynamicResolution":"0"}.items():
        require(value(camera, field)==setting, "Unexpected camera "+field)
    for field, setting in {"m_CameraType":"0","m_Cameras":"[]","m_AllowXRRendering":"0"}.items():
        require(value(extra,field)==setting, "Unexpected URP camera "+field)
    require(value(extra,"m_RendererIndex") in ("0","-1"), "Camera selects an unexpected renderer")


def check_rendering():
    data = SETTINGS/"PC_Renderer.asset"
    rp = SETTINGS/"PC_RPAsset.asset"
    global_asset = SETTINGS/"UniversalRenderPipelineGlobalSettings.asset"
    g = text(PROJECT/"GraphicsSettings.asset")
    asset_ref(g,"m_CustomRenderPipeline",guid(rp))
    asset_ref(g,"UnityEngine.Rendering.Universal.UniversalRenderPipeline",guid(global_asset))
    q = text(PROJECT/"QualitySettings.asset")
    asset_ref(q,"customRenderPipeline",guid(rp))
    require(value(q,"m_CurrentQuality")=="0" and value(q,"Standalone")=="0", "Standalone quality tier")
    rp_body = documents(rp)[11400000][1]
    asset_ref(rp_body,"m_Script",PIPELINE_ASSET)
    for field, setting in {"m_DefaultRendererIndex":"0","m_RequireDepthTexture":"1",
                           "m_SupportsHDR":"1","m_MSAA":"1","m_RenderScale":"1"}.items():
        require(value(rp_body,field)==setting, "Unexpected pipeline "+field)
    require(re.search(r"m_RendererDataList:\s*- \{fileID: 11400000, guid: "+guid(data)+r"\b", rp_body),
            "Default renderer does not resolve to PC_Renderer")
    graph = documents(global_asset)[11400000][1]
    asset_ref(graph,"m_Script",GLOBAL_SETTINGS)
    asset_ref(graph,"m_VolumeProfile",guid(SETTINGS/"DefaultVolumeProfile.asset"))
    settings = re.search(r"- rid: (\d+)\s*type: \{class: RenderGraphSettings,[^}]+\}\s*data:\s*[^-]*?m_EnableRenderCompatibilityMode: (\d+)",graph)
    require(settings is not None and settings[2]=="0", "Compatibility mode enabled or absent")
    require(re.search(r"- rid: "+settings[1]+r"\b", graph.split("references:")[0]), "RenderGraph settings disconnected")
    docs = documents(data)
    renderer = docs[11400000][1]
    asset_ref(renderer,"m_Script",RENDERER_DATA)
    require(value(renderer,"m_RenderingMode")=="0" and value(renderer,"m_IntermediateTextureMode")=="1",
            "Expected Forward and an intermediate camera texture")
    linked = single(re.findall(r"m_RendererFeatures:\s*- \{fileID: (-?\d+)\}",renderer), "renderer feature link")
    require(int(linked) in docs and int(linked)!=11400000, "Missing surface feature subasset")
    require(value(renderer,"m_RendererFeatureMap")==struct.pack("<q", int(linked)).hex(), "Renderer feature map ID mismatch")
    feature = docs[int(linked)][1]
    asset_ref(feature,"m_Script",guid(ASSETS/"Rendering/FluidSurfaceFeature.cs"))
    require(value(feature,"m_Active")=="1" and value(feature,"m_Enabled")=="1","Disabled water renderer feature")
    player = text(PROJECT/"ProjectSettings.asset")
    for name, expected in {"m_ActiveColorSpace":"1","resizableWindow":"1","enableFrameTimingStats":"1","activeInputHandler":"0"}.items():
        require(value(player,name)==expected,f"Unexpected PlayerSetting {name}")
    platforms = dict(re.findall(r"- m_BuildTarget: (\w+)\s+m_APIs: (\w+)\s+m_Automatic: 0",player))
    require(platforms.get("MacStandaloneSupport")=="10000000" and platforms.get("WindowsStandaloneSupport")=="02000000",
            "Expected Metal and D3D11 target APIs")


def check_packages():
    manifest = json.loads(text(ROOT/"Packages/manifest.json"))["dependencies"]
    lock = json.loads(text(ROOT/"Packages/packages-lock.json"))["dependencies"]
    queue = deque((key,0) for key in manifest)
    depths = {}
    while queue:
        key, depth = queue.popleft()
        if key in depths:
            continue
        require(key in lock, f"Missing {key} from package closure")
        entry = lock[key]
        require(entry["depth"]==depth, f"Incorrect graph depth for {key}")
        require(re.fullmatch(r"\d+\.\d+\.\d+", entry["version"]),f"Expected exact package version for {key}")
        if depth==0:
            require(manifest[key]==entry["version"], f"Direct dependency pin mismatch {key}")
        require(entry["source"]=="builtin" or (entry["source"]=="registry" and entry.get("url")=="https://packages.unity.com"),
                f"Unexpected package source {key}")
        depths[key] = depth
        queue.extend((dep,depth+1) for dep in entry["dependencies"])
    require(set(lock)==set(depths), "Package lock contains orphans")
    for key in ("render-pipelines.universal","render-pipelines.core","shadergraph"):
        require(lock["com.unity."+key]["version"]=="17.3.0","Unexpected SRP package family")
    require(not any(k.startswith("com.unity.xr.") for k in lock),"Unexpected XR loader")
    return len(lock)


if __name__=="__main__":
    check_scene()
    check_rendering()
    n=check_packages()
    print(f"Passed serialized scene, renderer attachments, supported camera, project settings and {n}-package closure")
