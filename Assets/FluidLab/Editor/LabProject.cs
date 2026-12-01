using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.SceneManagement;

namespace FluidLab.Editor
{
    public static class LabProject
    {
        public const string ScenePath = "Assets/FluidLab/Scenes/FluidLab.unity";
        public const string PipelinePath = "Assets/FluidLab/Settings/PC_RPAsset.asset";
        public const string RendererPath = "Assets/FluidLab/Settings/PC_Renderer.asset";

        [MenuItem("FluidLab/Initialize lab")]
        public static void Initialize()
        {
            if (!Application.isBatchMode && SceneManager.GetActiveScene().isDirty &&
                !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            Directory.CreateDirectory("Assets/FluidLab/Settings");
            Directory.CreateDirectory("Assets/FluidLab/Scenes");
            AssetDatabase.Refresh();
            const string presetDir = "Assets/Resources/FluidLab/Presets";
            Directory.CreateDirectory(presetDir);
            AssetDatabase.Refresh();
            foreach (LabPreset kind in Enum.GetValues(typeof(LabPreset)))
            {
                string path = presetDir+"/"+kind+".asset";
                if (AssetDatabase.LoadAssetAtPath<LabPresetCard>(path)) continue;
                var card = ScriptableObject.CreateInstance<LabPresetCard>();
                card.experiment = kind;
                card.initialView = kind == LabPreset.Inspect ? FluidView.Particles : FluidView.Water;
                AssetDatabase.CreateAsset(card,path);
            }
            var renderer = AssetDatabase.LoadAssetAtPath<UniversalRendererData>(RendererPath);
            if (!renderer)
            {
                renderer = ScriptableObject.CreateInstance<UniversalRendererData>();
                AssetDatabase.CreateAsset(renderer,RendererPath);
            }
            renderer.renderingMode = RenderingMode.Forward;
            renderer.depthPrimingMode = DepthPrimingMode.Disabled;
            renderer.copyDepthMode = CopyDepthMode.AfterOpaques;
            renderer.intermediateTextureMode = IntermediateTextureMode.Always;
            var feature = renderer.rendererFeatures.OfType<FluidSurfaceFeature>().SingleOrDefault();
            if (!feature)
            {
                feature = ScriptableObject.CreateInstance<FluidSurfaceFeature>();
                feature.name = "Fluid surface";
                AssetDatabase.AddObjectToAsset(feature,renderer);
                renderer.rendererFeatures.Add(feature);
            }
            feature.SetActive(true);
            EditorUtility.SetDirty(renderer);
            var pipeline = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(PipelinePath);
            if (!pipeline)
            {
                pipeline = UniversalRenderPipelineAsset.Create(renderer);
                AssetDatabase.CreateAsset(pipeline,PipelinePath);
            }
            var config = new SerializedObject(pipeline);
            var renderers = config.FindProperty("m_RendererDataList");
            renderers.arraySize = 1;
            renderers.GetArrayElementAtIndex(0).objectReferenceValue = renderer;
            config.FindProperty("m_DefaultRendererIndex").intValue = 0;
            config.FindProperty("m_OpaqueDownsampling").intValue = 0;
            config.ApplyModifiedPropertiesWithoutUndo();
            pipeline.supportsHDR = true;
            pipeline.supportsCameraDepthTexture = true;
            pipeline.msaaSampleCount = 1;
            pipeline.renderScale = 1;
            GraphicsSettings.defaultRenderPipeline = QualitySettings.renderPipeline = pipeline;
            PlayerSettings.colorSpace = ColorSpace.Linear;
            PlayerSettings.enableFrameTimingStats = true;
            EditorUtility.SetDirty(pipeline);
            var scene = File.Exists(ScenePath) ? EditorSceneManager.OpenScene(ScenePath) :
                EditorSceneManager.NewScene(NewSceneSetup.EmptyScene,NewSceneMode.Single);
            var camera = Camera.main;
            if (camera == null)
            {
                camera = new GameObject("Main Camera",typeof(Camera)).GetComponent<Camera>();
                camera.tag = "MainCamera";
            }
            camera.orthographic = false;
            camera.stereoTargetEye = StereoTargetEyeMask.None;
            camera.allowHDR = true;
            camera.allowMSAA = camera.allowDynamicResolution = false;
            camera.fieldOfView = 42;
            camera.nearClipPlane = .05f;
            camera.farClipPlane = 40;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = new Color(.105f,.145f,.17f);
            var rotation = Quaternion.Euler(19,-10,0);
            camera.transform.SetPositionAndRotation(new Vector3(0,.56f,0)-rotation*Vector3.forward*4.45f,rotation);
            var settings = camera.GetUniversalAdditionalCameraData();
            settings.SetRenderer(0);
            settings.renderPostProcessing = false;
            settings.allowXRRendering = false;
            var driver = UnityEngine.Object.FindFirstObjectByType<SimulationDriver>();
            var rig = driver ? driver.gameObject : new GameObject("Water experiment",typeof(SimulationDriver));
            if (!rig.GetComponent<LabController>()) rig.AddComponent<LabController>();
            if (!rig.GetComponent<LabVerification>()) rig.AddComponent<LabVerification>();
            if (!UnityEngine.Object.FindFirstObjectByType<Light>())
            {
                var light = new GameObject("Directional Light",typeof(Light)).GetComponent<Light>();
                light.type = LightType.Directional;
                light.transform.rotation = Quaternion.Euler(50,-30,0);
            }
            if (!EditorSceneManager.SaveScene(scene,ScenePath)) throw new IOException("Could not save " + ScenePath);
            EditorBuildSettings.scenes = new[]{new EditorBuildSettingsScene(ScenePath,true)};
            AssetDatabase.SaveAssets();
            CheckSetup();
        }

        public static void CheckSetup()
        {
            var rp = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(PipelinePath);
            var data = AssetDatabase.LoadAssetAtPath<UniversalRendererData>(RendererPath);
            if (!rp || !data || GraphicsSettings.defaultRenderPipeline != rp || rp.msaaSampleCount != 1 ||
                rp.renderScale != 1 || !rp.supportsHDR || !rp.supportsCameraDepthTexture ||
                data.renderingMode != RenderingMode.Forward || PlayerSettings.colorSpace != ColorSpace.Linear ||
                data.rendererFeatures.Count(f => f is FluidSurfaceFeature && f.isActive) != 1)
                throw new InvalidOperationException("Incomplete FluidLab pipeline or renderer feature");
            if (!AssetDatabase.LoadAssetAtPath<SceneAsset>(ScenePath) || !EditorBuildSettings.scenes.Any(s=>s.enabled && s.path==ScenePath))
                throw new InvalidOperationException("Lab scene missing from enabled build scenes");
            foreach (LabPreset kind in Enum.GetValues(typeof(LabPreset))) LabPresetCard.Load(kind);
            foreach (var name in new[]{"Probe","Motion","Grid","Constraints"})
            {
                var shader = Resources.Load<ComputeShader>("FluidLab/Simulation/"+name);
                if (!shader) throw new InvalidOperationException("Missing compute resource "+name);
                foreach (var message in ShaderUtil.GetComputeShaderMessages(shader))
                    if (message.severity == UnityEditor.Rendering.ShaderCompilerMessageSeverity.Error)
                        throw new InvalidOperationException(name+" "+message.message);
            }
            foreach (var name in new[]{"FluidLab/Bench","FluidLab/Rendering/Surface","FluidLab/Rendering/ProbePlate"})
            {
                var shader=Resources.Load<Shader>(name);
                if (!shader || ShaderUtil.ShaderHasError(shader)) throw new InvalidOperationException("Shader import failed "+name);
            }
        }

        public static void CaptureEditor()
        {
            CheckSetup();
            EditorSceneManager.OpenScene(ScenePath);
            Environment.SetEnvironmentVariable("FLUIDLAB_EDITOR_CAPTURE","1");
            ConnectEditorCapture();
            EditorApplication.EnterPlaymode();
        }

        [InitializeOnLoadMethod]
        static void ConnectEditorCapture()
        {
            if (Environment.GetEnvironmentVariable("FLUIDLAB_EDITOR_CAPTURE") == "1")
                LabVerification.EditorDone = code => EditorApplication.delayCall += () => EditorApplication.Exit(code);
        }

        [Serializable] sealed class BuildInfo { public string sha,editor,urp,target,configuration,inputDigest; }

        public static void Build()
        {
            CheckSetup();
            var target = EditorUserBuildSettings.activeBuildTarget;
            if (target != BuildTarget.StandaloneOSX && target != BuildTarget.StandaloneWindows64 ||
                !BuildPipeline.IsBuildTargetSupported(BuildTargetGroup.Standalone,target))
                throw new NotSupportedException(target+" module unavailable");
            string sha=Environment.GetEnvironmentVariable("FLUIDLAB_SHA");
            string digest=Environment.GetEnvironmentVariable("FLUIDLAB_DIGEST");
            if (sha?.Length != 40 || digest?.Length != 64) throw new InvalidOperationException("Missing build source provenance");
            string root = Environment.GetEnvironmentVariable("FLUIDLAB_OUTPUT");
            string playerDir = Path.Combine(root,"Player");
            if (Directory.Exists(playerDir)) throw new IOException("Player directory already exists. Archive previous build first.");
            Directory.CreateDirectory(playerDir);
            string architecture = target == BuildTarget.StandaloneOSX ? "arm64" : "x64";
            EditorUserBuildSettings.SetPlatformSettings(BuildPipeline.GetBuildTargetName(target),"Architecture",architecture);
            string info = JsonUtility.ToJson(new BuildInfo { sha=sha,editor=Application.unityVersion,
                urp=UnityEditor.PackageManager.PackageInfo.FindForAssembly(typeof(UniversalRenderPipelineAsset).Assembly).version,
                target=target.ToString(),configuration="Release",inputDigest=digest },true);
            File.WriteAllText(Path.Combine(root,"build-info.json"),info);
            var report = BuildPipeline.BuildPlayer(new BuildPlayerOptions { scenes=new[]{ScenePath},target=target,
                locationPathName=Path.Combine(playerDir,target == BuildTarget.StandaloneOSX ? "FluidLab.app" : "FluidLab.exe"),
                options=BuildOptions.StrictMode | BuildOptions.CleanBuildCache });
            if (report.summary.result != BuildResult.Succeeded || report.summary.totalErrors != 0)
                throw new InvalidOperationException("Build failed "+report.summary.result);
        }
    }

    public sealed class BuildProvenance : BuildPlayerProcessor
    {
        public override void PrepareForBuild(BuildPlayerContext context)
        {
            var root=Environment.GetEnvironmentVariable("FLUIDLAB_OUTPUT");
            if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("FLUIDLAB_SHA"))) return;
            context.AddAdditionalPathToStreamingAssets(Path.Combine(root,"build-info.json"),"build-info.json");
        }
    }
}
