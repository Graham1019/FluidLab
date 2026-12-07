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

namespace FluidLab.Editor
{
    public static class LabProject
    {
        public const string ScenePath = "Assets/FluidLab/Scenes/FluidLab.unity";
        public const string PipelinePath = "Assets/FluidLab/Settings/PC_RPAsset.asset";
        public const string RendererPath = "Assets/FluidLab/Settings/PC_Renderer.asset";

        const string Presets = "Assets/Resources/FluidLab/Presets";

        [MenuItem("FluidLab/Initialize missing lab assets")]
        public static void Initialize()
        {
            // An imported checkout only needs validation. Never open or save its scene here.
            if (File.Exists(ScenePath) && File.Exists(RendererPath) && File.Exists(PipelinePath) &&
                Enum.GetNames(typeof(LabPreset)).All(name => File.Exists(Presets + "/" + name + ".asset")) &&
                AssetDatabase.LoadAssetAtPath<UniversalRendererData>(RendererPath) is UniversalRendererData renderer &&
                renderer.rendererFeatures.Any(f => f is FluidSurfaceFeature))
            {
                CheckSetup();
                return;
            }
            Configure(false);
        }

        [MenuItem("FluidLab/Force rebuild lab defaults...")]
        public static void ForceRebuild()
        {
            if (!Application.isBatchMode && !EditorUtility.DisplayDialog("Rebuild FluidLab defaults?",
                "This writes the lab scene, presets, renderer, pipeline and project settings.", "Rebuild", "Cancel")) return;
            Configure(true);
        }

        static T Existing<T>(string path) where T : UnityEngine.Object
        {
            var asset = AssetDatabase.LoadAssetAtPath<T>(path);
            if (!asset && File.Exists(path))
                throw new InvalidDataException("Existing asset could not be loaded: " + path);
            return asset;
        }

        static void Configure(bool force)
        {
            bool createScene = !File.Exists(ScenePath);
            if ((force || createScene) && !Application.isBatchMode &&
                !EditorSceneManager.SaveCurrentModifiedScenesIfUserWantsTo()) return;
            Directory.CreateDirectory("Assets/FluidLab/Settings");
            Directory.CreateDirectory("Assets/FluidLab/Scenes");
            Directory.CreateDirectory(Presets);
            AssetDatabase.Refresh();
            foreach (LabPreset kind in Enum.GetValues(typeof(LabPreset)))
            {
                string path = Presets + "/" + kind + ".asset";
                var card = Existing<LabPresetCard>(path);
                if (card && !force) continue;
                bool create = !card;
                if (create) card = ScriptableObject.CreateInstance<LabPresetCard>();
                card.experiment = kind;
                card.initialView = kind == LabPreset.Inspect ? FluidView.Particles : FluidView.Water;
                card.pitch = 19;
                card.yaw = -10;
                card.distance = 4.45f;
                if (create) AssetDatabase.CreateAsset(card,path);
                else SaveChanges(card);
            }
            var renderer = Existing<UniversalRendererData>(RendererPath);
            bool newRenderer = !renderer;
            if (newRenderer)
            {
                renderer = ScriptableObject.CreateInstance<UniversalRendererData>();
                AssetDatabase.CreateAsset(renderer,RendererPath);
            }
            if (force || newRenderer)
            {
                renderer.renderingMode = RenderingMode.Forward;
                renderer.depthPrimingMode = DepthPrimingMode.Disabled;
                renderer.copyDepthMode = CopyDepthMode.AfterOpaques;
                renderer.intermediateTextureMode = IntermediateTextureMode.Always;
            }
            var feature = renderer.rendererFeatures.OfType<FluidSurfaceFeature>().SingleOrDefault();
            bool newFeature = !feature;
            if (newFeature)
            {
                feature = ScriptableObject.CreateInstance<FluidSurfaceFeature>();
                feature.name = "Fluid surface";
                AssetDatabase.AddObjectToAsset(feature,renderer);
                renderer.rendererFeatures.Add(feature);
            }
            if (force || newFeature)
            {
                feature.SetActive(true);
                EditorUtility.SetDirty(feature);
                SaveChanges(renderer);
            }
            var pipeline = Existing<UniversalRenderPipelineAsset>(PipelinePath);
            bool newPipeline = !pipeline;
            if (newPipeline)
            {
                pipeline = UniversalRenderPipelineAsset.Create(renderer);
                AssetDatabase.CreateAsset(pipeline,PipelinePath);
            }
            if (force || newPipeline)
            {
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
                SaveChanges(pipeline);
                if (force || !GraphicsSettings.defaultRenderPipeline) GraphicsSettings.defaultRenderPipeline = pipeline;
                if (force || !QualitySettings.renderPipeline) QualitySettings.renderPipeline = pipeline;
                if (force)
                {
                    PlayerSettings.colorSpace = ColorSpace.Linear;
                    PlayerSettings.enableFrameTimingStats = true;
                }
            }
            else if (newRenderer)
            {
                var config = new SerializedObject(pipeline);
                var list = config.FindProperty("m_RendererDataList");
                int index = config.FindProperty("m_DefaultRendererIndex").intValue;
                if (index >= 0 && index < list.arraySize)
                {
                    var slot = list.GetArrayElementAtIndex(index);
                    if (!slot.objectReferenceValue)
                    {
                        slot.objectReferenceValue = renderer;
                        config.ApplyModifiedPropertiesWithoutUndo();
                        SaveChanges(pipeline);
                    }
                }
            }
            if (force || createScene) WriteScene(createScene);
            if (force) EditorBuildSettings.scenes = new[]{new EditorBuildSettingsScene(ScenePath,true)};
            else if (createScene && !EditorBuildSettings.scenes.Any(s => s.path == ScenePath))
                EditorBuildSettings.scenes = EditorBuildSettings.scenes.Append(new EditorBuildSettingsScene(ScenePath,true)).ToArray();
            CheckSetup();
        }

        static void SaveChanges(UnityEngine.Object asset)
        {
            EditorUtility.SetDirty(asset);
            AssetDatabase.SaveAssetIfDirty(asset);
        }

        static void WriteScene(bool create)
        {
            var scene = create ? EditorSceneManager.NewScene(NewSceneSetup.EmptyScene,NewSceneMode.Single) :
                EditorSceneManager.OpenScene(ScenePath);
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
        }

        public static void CheckSetup()
        {
            var rp = AssetDatabase.LoadAssetAtPath<UniversalRenderPipelineAsset>(PipelinePath);
            var data = AssetDatabase.LoadAssetAtPath<UniversalRendererData>(RendererPath);
            if (!rp || !data || GraphicsSettings.defaultRenderPipeline != rp ||
                (QualitySettings.renderPipeline && QualitySettings.renderPipeline != rp) || rp.msaaSampleCount != 1 ||
                rp.renderScale != 1 || !rp.supportsHDR || !rp.supportsCameraDepthTexture ||
                data.renderingMode != RenderingMode.Forward || PlayerSettings.colorSpace != ColorSpace.Linear ||
                data.rendererFeatures.Count(f => f is FluidSurfaceFeature && f.isActive) != 1)
                throw new InvalidOperationException("Incomplete FluidLab pipeline or renderer feature");
            var config = new SerializedObject(rp);
            var list = config.FindProperty("m_RendererDataList");
            int index = config.FindProperty("m_DefaultRendererIndex").intValue;
            if (index < 0 || index >= list.arraySize || list.GetArrayElementAtIndex(index).objectReferenceValue != data)
                throw new InvalidOperationException("Default URP renderer differs from the FluidLab renderer");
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
            // On a fresh checkout Search creates its local index on the first Editor update.
            // Let startup callbacks run in Edit Mode before they lose permission to create it.
            EditorApplication.delayCall += () => EditorApplication.EnterPlaymode();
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
