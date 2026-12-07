using UnityEngine;
using UnityEngine.Experimental.Rendering;
using UnityEngine.Rendering;
using UnityEngine.Rendering.RenderGraphModule;
using UnityEngine.Rendering.Universal;

namespace FluidLab
{
    public enum FluidView { Water, Particles, Density, Speed, Neighbors, Grid, Depth, Thickness, Normals }

    public sealed class FluidSurfaceFeature : ScriptableRendererFeature
    {
        public static FluidView View { get; set; } = FluidView.Water;
        internal static SurfaceProbe Probe;
        internal static System.Action<FluidView,int,int> CompositeObserved;
        Material material;
        SurfacePass pass;

        public override void Create()
        {
            CoreUtils.Destroy(material);
            var shader = Resources.Load<Shader>("FluidLab/Rendering/Surface");
            if (!shader)
            {
                Debug.LogError("FluidLab could not load the screen-space water shader.");
                pass = null;
                return;
            }
            material = CoreUtils.CreateEngineMaterial(shader);
            pass = new SurfacePass(material);
        }

        public override void AddRenderPasses(ScriptableRenderer renderer, ref RenderingData renderingData)
        {
            var camera = renderingData.cameraData;
            if (pass != null && camera.cameraType == CameraType.Game && !camera.camera.orthographic &&
                camera.renderType == CameraRenderType.Base)
                renderer.EnqueuePass(pass);
        }

        protected override void Dispose(bool disposing)
        {
            CoreUtils.Destroy(material);
            pass = null;
        }

        internal sealed class SurfaceProbe
        {
            public Camera Camera;
            public GraphicsBuffer Positions, Velocities, Diagnostics;
            public int Count;
            public bool IgnoreOccluder;
            public float Radius;
            public RTHandle Metrics, Appearance;
            public int Measurements;
        }

        sealed class SurfacePass : ScriptableRenderPass
        {
            enum Stage { Snapshot, Front, Thickness, Bilateral, Normals, Composite, Probe }
            readonly Material material;
            readonly MaterialPropertyBlock properties = new MaterialPropertyBlock();

            public SurfacePass(Material material)
            {
                this.material = material;
                renderPassEvent = RenderPassEvent.AfterRenderingSkybox;
                requiresIntermediateTexture = true;
                ConfigureInput(ScriptableRenderPassInput.Depth);
            }

            struct Frame
            {
                public int Count;
                public Vector4 Size, Domain;
                public float Radius;
                public FluidView View;
                public BufferHandle Positions, Velocities, Diagnostics;
                public SurfaceProbe Probe;
            }

            struct Inputs
            {
                public TextureHandle InputColor, InputDepth, SceneColor, Opaque, Front, Filtered, Thickness, Attributes, Normals;
                public Vector4 Axis;
            }

            sealed class Draw
            {
                public Frame Frame;
                public Inputs Inputs;
                public Stage Stage;
                public Material Material;
                public MaterialPropertyBlock Properties;
            }

            static TextureHandle Texture(RenderGraph graph, Frame frame, string name, GraphicsFormat format)
            {
                return graph.CreateTexture(new TextureDesc((int)frame.Size.x, (int)frame.Size.y)
                {
                    name = name,
                    format = format,
                    filterMode = FilterMode.Point,
                    wrapMode = TextureWrapMode.Clamp,
                    clearBuffer = true,
                    clearColor = Color.clear
                });
            }

            public override void RecordRenderGraph(RenderGraph graph, ContextContainer frameData)
            {
                var cam = frameData.Get<UniversalCameraData>();
                var resources = frameData.Get<UniversalResourceData>();
                var sim = SimulationDriver.Active;
                var probe = FluidSurfaceFeature.Probe;
                if (probe != null && probe.Camera != cam.camera) return;
                if (probe == null && (sim == null || sim.Positions == null || sim.ParticleCount == 0)) return;

                var descriptor = cam.cameraTargetDescriptor;
                if (resources.isActiveTargetBackBuffer || descriptor.msaaSamples != 1 || descriptor.dimension != TextureDimension.Tex2D)
                {
                    Debug.LogError("FluidLab needs an intermediate 2D camera target with one sample.");
                    return;
                }

                int w = descriptor.width, h = descriptor.height;
                var frame = new Frame
                {
                    Size = new Vector4(w,h,1f/w,1f/h),
                    Count = probe == null ? sim.ParticleCount : probe.Count,
                    Radius = probe == null ? .78f * sim.Spacing : probe.Radius,
                    Positions = graph.ImportBuffer(probe == null ? sim.Positions : probe.Positions),
                    Velocities = graph.ImportBuffer(probe == null ? sim.Velocities : probe.Velocities),
                    Diagnostics = graph.ImportBuffer(probe == null ? sim.Diagnostics : probe.Diagnostics),
                    Domain = probe == null ? new Vector4(sim.TankMin.x,sim.TankMin.y,sim.TankMin.z,sim.SupportRadius) : Vector4.one,
                    View = FluidSurfaceFeature.View,
                    Probe = probe
                };

                var cameraColor = resources.activeColorTexture;
                var cameraDepth = resources.activeDepthTexture;
                var scene = Texture(graph, frame, "FluidLab opaque HDR", GraphicsFormat.R16G16B16A16_SFloat);
                var opaque = Texture(graph, frame, "FluidLab opaque eye", GraphicsFormat.R32_SFloat);
                var raw = Texture(graph, frame, "FluidLab front eye", GraphicsFormat.R32_SFloat);
                var nearest = Texture(graph, frame, "FluidLab splat depth", GraphicsFormat.D32_SFloat);
                var attr = Texture(graph, frame, "FluidLab attributes", GraphicsFormat.R16G16B16A16_SFloat);
                var chord = Texture(graph, frame, "FluidLab thickness", GraphicsFormat.R32_SFloat);
                var temp = Texture(graph, frame, "FluidLab horizontal eye", GraphicsFormat.R32_SFloat);
                var smooth = Texture(graph, frame, "FluidLab smooth eye", GraphicsFormat.R32_SFloat);
                var normal = Texture(graph, frame, "FluidLab view normal", GraphicsFormat.R16G16B16A16_SFloat);

                Add(graph, frame, Stage.Snapshot, new Inputs { InputColor = cameraColor, InputDepth = cameraDepth }, scene, opaque);
                Add(graph, frame, Stage.Front, new Inputs { Opaque = opaque }, raw, attr, nearest);
                Add(graph, frame, Stage.Thickness, new Inputs { Opaque = opaque }, chord);
                Add(graph, frame, Stage.Bilateral, new Inputs { Filtered = raw, Opaque = opaque, Axis = new Vector4(1,0,0,0) }, temp);
                Add(graph, frame, Stage.Bilateral, new Inputs { Filtered = temp, Opaque = opaque, Axis = new Vector4(0,1,0,0) }, smooth);
                Add(graph, frame, Stage.Normals, new Inputs { Filtered = smooth }, normal);
                Add(graph, frame, Stage.Composite, new Inputs
                {
                    SceneColor = scene, Opaque = opaque, Front = raw, Filtered = smooth,
                    Thickness = chord, Attributes = attr, Normals = normal
                }, cameraColor, depth: cameraDepth);

                if (probe != null)
                    Add(graph, frame, Stage.Probe, new Inputs
                    {
                        InputColor = cameraColor, InputDepth = cameraDepth, SceneColor = scene, Opaque = opaque,
                        Front = raw, Filtered = smooth, Thickness = chord, Normals = normal
                    }, graph.ImportTexture(probe.Metrics), graph.ImportTexture(probe.Appearance));
            }

            void Add(RenderGraph graph, Frame frame, Stage stage, Inputs input, TextureHandle target,
                TextureHandle target1 = default, TextureHandle depth = default)
            {
                using var builder = graph.AddRasterRenderPass<Draw>(PassName(stage, input.Axis), out var data);
                data.Stage = stage;
                data.Frame = frame;
                data.Inputs = input;
                data.Material = material;
                data.Properties = properties;
                bool composite = stage == Stage.Composite;
                builder.SetRenderAttachment(target, 0, composite ? AccessFlags.ReadWrite : AccessFlags.Write);
                if (target1.IsValid()) builder.SetRenderAttachment(target1, 1, AccessFlags.Write);
                if (depth.IsValid()) builder.SetRenderAttachmentDepth(depth, composite ? AccessFlags.ReadWrite : AccessFlags.Write);
                Read(builder,input.InputColor);
                Read(builder,input.InputDepth);
                Read(builder,input.SceneColor);
                Read(builder,input.Opaque);
                Read(builder,input.Front);
                Read(builder,input.Filtered);
                Read(builder,input.Thickness);
                Read(builder,input.Attributes);
                Read(builder,input.Normals);
                if (stage == Stage.Front || stage == Stage.Thickness) builder.UseBuffer(frame.Positions, AccessFlags.Read);
                if (stage == Stage.Front)
                {
                    builder.UseBuffer(frame.Velocities, AccessFlags.Read);
                    builder.UseBuffer(frame.Diagnostics, AccessFlags.Read);
                }
                builder.SetRenderFunc(static (Draw draw, RasterGraphContext context) => Execute(draw,context));
            }

            static string PassName(Stage stage, Vector4 axis)
            {
                switch (stage)
                {
                    case Stage.Snapshot: return "FluidLab.Rendering.Opaque snapshot";
                    case Stage.Front: return "FluidLab.Rendering.Nearest surface";
                    case Stage.Thickness: return "FluidLab.Rendering.Visible chords";
                    case Stage.Bilateral: return axis.x > 0 ? "FluidLab.Rendering.Bilateral X" : "FluidLab.Rendering.Bilateral Y";
                    case Stage.Normals: return "FluidLab.Rendering.Normals";
                    case Stage.Composite: return "FluidLab.Rendering.Composite";
                    default: return "FluidLab.Validation.Camera attachments";
                }
            }

            static void Read(IRasterRenderGraphBuilder builder, TextureHandle texture)
            {
                if (texture.IsValid()) builder.UseTexture(texture, AccessFlags.Read);
            }

            static void Bind(MaterialPropertyBlock block, string name, TextureHandle texture)
            {
                if (texture.IsValid()) block.SetTexture(name, (Texture)texture);
            }

            static void Execute(Draw data, RasterGraphContext context)
            {
                var block = data.Properties;
                block.Clear();
                var f = data.Frame;
                var i = data.Inputs;
                bool particleDraw = data.Stage == Stage.Front || data.Stage == Stage.Thickness;
                if (particleDraw && f.Count == 0) return;
                block.SetVector("_PixelSize",f.Size);
                block.SetVector("_Domain",f.Domain);
                block.SetFloat("_ParticleRadius",f.Radius);
                block.SetInteger("_ViewMode",(int)f.View);
                block.SetInteger("_IgnoreOccluder",f.Probe != null && f.Probe.IgnoreOccluder ? 1 : 0);
                block.SetVector("_FilterAxis",i.Axis);
                if (particleDraw) block.SetBuffer("_Positions",(GraphicsBuffer)f.Positions);
                if (data.Stage == Stage.Front)
                {
                    block.SetBuffer("_Velocities",(GraphicsBuffer)f.Velocities);
                    block.SetBuffer("_Diagnostics",(GraphicsBuffer)f.Diagnostics);
                }
                Bind(block,"_InputColor",i.InputColor);
                if (i.InputDepth.IsValid())
                    block.SetTexture("_InputDepth",(RenderTexture)i.InputDepth,RenderTextureSubElement.Depth);
                Bind(block,"_SceneColor",i.SceneColor);
                Bind(block,"_OpaqueEye",i.Opaque);
                Bind(block,"_Front",i.Front);
                Bind(block,"_Filtered",i.Filtered);
                Bind(block,"_Thickness",i.Thickness);
                Bind(block,"_Attributes",i.Attributes);
                Bind(block,"_Normals",i.Normals);
                context.cmd.DrawProcedural(Matrix4x4.identity,data.Material,(int)data.Stage,MeshTopology.Triangles,
                    particleDraw ? 6 : 3, particleDraw ? f.Count : 1, block);
                if (data.Stage == Stage.Composite && f.Probe == null)
                    CompositeObserved?.Invoke(f.View,(int)f.Size.x,(int)f.Size.y);
                if (data.Stage == Stage.Probe) ++f.Probe.Measurements;
            }
        }
    }
}
