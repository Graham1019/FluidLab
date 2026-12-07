using System;
using System.Collections;
using System.Globalization;
using UnityEngine;
using UnityEngine.Experimental.Rendering;
using UnityEngine.Rendering;

namespace FluidLab
{
    public static class FluidSurfaceValidation
    {
        const int Layer = 30;
        static readonly Vector3 Origin = new Vector3(0, 40, 0);

        struct SceneCase
        {
            public string Name;
            public int Count;
            public float PlateZ, EyeX;
            public FluidView View;
            public bool Mutate;
            public SceneCase(string name, int count, float plate, float x = 0, bool mutate = false, FluidView view = FluidView.Water)
            {
                Name = name; Count = count; PlateZ = plate; EyeX = x; Mutate = mutate; View = view;
            }
        }

        static void Close(float value, float expected, float tolerance, string label)
        {
            if (!float.IsFinite(value) || Mathf.Abs(value - expected) > tolerance)
                throw new InvalidOperationException($"{label}: observed {value:R}, expected {expected:R} ± {tolerance:R}");
        }

        static void Require(bool condition, string message)
        {
            if (!condition) throw new InvalidOperationException(message);
        }

        static RenderTexture Target(string name, int w, int h, GraphicsFormat color, bool depth)
        {
            var rt = new RenderTexture(new RenderTextureDescriptor(w,h)
            {
                graphicsFormat = color, depthStencilFormat = depth ? GraphicsFormat.D32_SFloat : GraphicsFormat.None,
                msaaSamples = 1, volumeDepth = 1, dimension = TextureDimension.Tex2D
            }) { name = name, filterMode = FilterMode.Point };
            if (!rt.Create())
            {
                CoreUtils.Destroy(rt);
                throw new InvalidOperationException("Failed to create " + name);
            }
            return rt;
        }

        static void FreeTarget(ref RenderTexture texture)
        {
            if (texture == null) return;
            texture.Release();
            CoreUtils.Destroy(texture);
            texture = null;
        }

        // Pump once per Player frame. Exception propagation is owned by the calling validation runner.
        public static IEnumerator Run(Camera original, Action<string> record)
        {
            if (original == null || SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null || !SystemInfo.supportsAsyncGPUReadback)
                throw new InvalidOperationException("Surface validation needs a game camera, GPU and texture readback.");
            if (FluidSurfaceFeature.Probe != null) throw new InvalidOperationException("A surface probe is already active.");

            var probe = new FluidSurfaceFeature.SurfaceProbe { Radius = 1 };
            var oldView = FluidSurfaceFeature.View;
            bool oldEnabled = original.enabled;
            GameObject rig = null, plate = null;
            Material plateMaterial = null;
            RenderTexture color = null, metrics = null, appearance = null;
            try
            {
                rig = new GameObject("FluidLab analytical camera");
                var camera = rig.AddComponent<Camera>();
                original.enabled = false;
                camera.cullingMask = 1 << Layer;
                camera.fieldOfView = 60;
                camera.backgroundColor = Color.gray;
                camera.clearFlags = CameraClearFlags.SolidColor;
                camera.allowHDR = true;
                camera.allowMSAA = false;
                camera.nearClipPlane = .1f;
                camera.farClipPlane = 20;
                probe.Camera = camera;
                probe.Positions = new GraphicsBuffer(GraphicsBuffer.Target.Structured,2,16);
                probe.Velocities = new GraphicsBuffer(GraphicsBuffer.Target.Structured,2,16);
                probe.Diagnostics = new GraphicsBuffer(GraphicsBuffer.Target.Structured,2,16);
                probe.Positions.SetData(new Vector4[] { Origin + Vector3.forward * 3, Origin + Vector3.forward * 4 });
                probe.Velocities.SetData(new Vector4[2]);
                probe.Diagnostics.SetData(new Vector4[] { Vector4.one, Vector4.one });

                plate = GameObject.CreatePrimitive(PrimitiveType.Cube);
                plate.name = "FluidLab analytical occluder";
                plate.layer = Layer;
                plate.transform.localScale = new Vector3(18,18,.1f);
                var shader = Resources.Load<Shader>("FluidLab/Rendering/ProbePlate");
                Require(shader != null && shader.isSupported, "Probe plate shader unavailable.");
                plateMaterial = CoreUtils.CreateEngineMaterial(shader);
                plate.GetComponent<Renderer>().sharedMaterial = plateMaterial;
                FluidSurfaceFeature.Probe = probe;

                var cases = new SceneCase[]
                {
                    new SceneCase("empty",0,5), new SceneCase("single rear plate",1,5),
                    new SceneCase("overlapping",2,8), new SceneCase("separated layers",2,8), new SceneCase("front occluder",1,1.5f),
                    new SceneCase("cut chord",1,3), new SceneCase("mutated occlusion",1,3,mutate:true),
                    new SceneCase("same-state particles",1,5,view:FluidView.Particles),
                    new SceneCase("moved resized",1,5,.35f)
                };
                float fullChordRed = 0;
                foreach (var c in cases)
                {
                    bool resize = c.EyeX != 0;
                    int w = resize ? 257 : 193, h = resize ? 193 : 145;
                    if (!color || color.width != w)
                    {
                        camera.targetTexture = null;
                        probe.Metrics?.Release();
                        probe.Appearance?.Release();
                        FreeTarget(ref color); FreeTarget(ref metrics); FreeTarget(ref appearance);
                        color = Target("FluidLab probe camera",w,h,GraphicsFormat.R16G16B16A16_SFloat,true);
                        metrics = Target("FluidLab measured depth and thickness",w,h,GraphicsFormat.R32G32B32A32_SFloat,false);
                        appearance = Target("FluidLab measured appearance",w,h,GraphicsFormat.R32G32B32A32_SFloat,false);
                        probe.Metrics = RTHandles.Alloc(metrics);
                        probe.Appearance = RTHandles.Alloc(appearance);
                        camera.targetTexture = color;
                        camera.aspect = (float)w/h;
                    }
                    camera.transform.SetPositionAndRotation(Origin + Vector3.right*c.EyeX, Quaternion.identity);
                    plate.transform.position = Origin + Vector3.forward * (c.PlateZ+.05f);
                    bool separated = c.Name == "separated layers";
                    Vector3 second = separated ? new Vector3(2.05f,0,5) : Vector3.forward*4;
                    probe.Positions.SetData(new Vector4[] { Origin + Vector3.forward*3, Origin + second });
                    probe.Count = c.Count;
                    probe.IgnoreOccluder = c.Mutate;
                    FluidSurfaceFeature.View = c.View;
                    int previous = probe.Measurements;
                    double deadline = Time.realtimeSinceStartupAsDouble + 20;
                    do
                    {
                        yield return null;
                        Require(Time.realtimeSinceStartupAsDouble < deadline,"Timed out waiting for graph probe " + c.Name);
                    } while (probe.Measurements == previous);
                    var raw = AsyncGPUReadback.Request(metrics);
                    var rgb = AsyncGPUReadback.Request(appearance);
                    // A completed readback can expire on the next frame. Consume both in
                    // this test-only stall even if the driver finishes them on different frames.
                    raw.WaitForCompletion();
                    rgb.WaitForCompletion();
                    Require(!raw.hasError && !rgb.hasError, "Texture readback failed: " + c.Name);
                    var r = raw.GetData<Vector4>();
                    var a = rgb.GetData<Vector4>();
                    int center = w*(h/2)+w/2;
                    Vector4 m = r[center], v = a[center];
                    float half = Mathf.Sqrt(1-c.EyeX*c.EyeX);
                    float front = 3-half;
                    float length = c.Count == 0 ? 0 : Mathf.Max(0,Mathf.Min(3+half,c.PlateZ)-front);
                    if (c.Count == 2 && !separated) length += Mathf.Max(0,Mathf.Min(4+half,c.PlateZ)-(4-half));
                    Close(m.w,c.PlateZ,.005f,c.Name+" opaque attachment");
                    if (c.Mutate)
                    {
                        bool rejected = false;
                        try { Close(m.y,length,.008f,"occluded chord"); }
                        catch (InvalidOperationException) { rejected = true; }
                        Require(rejected, "Occlusion mutation survived the clipped-thickness assertion.");
                        Close(m.y,2,.008f,"uncut chord in negative control");
                    }
                    else
                    {
                        Close(m.y,length,.008f,c.Name+" chord");
                        Close(m.x,length > 0 ? front : 0,.008f,c.Name+" nearest sphere");
                        Close(m.z,length > 0 ? (c.View == FluidView.Water ? v.x : m.x) : c.PlateZ,.008f,c.Name+" final camera depth");
                        if (length > 0)
                        {
                            Close(v.x,front,.025f,c.Name+" bilateral result");
                            Require(v.w > .8f,c.Name+" normal faces away from camera");
                        }
                        int covered = 0, background = 0, backPixels = 0;
                        for (int j = 0; j < r.Length; ++j)
                        {
                            Require(float.IsFinite(a[j].w) && float.IsFinite(a[j].x) && float.IsFinite(r[j].x),c.Name+" invalid surface");
                            if (r[j].x > 0)
                            {
                                ++covered;
                                bool back = separated && r[j].x > 3.5f;
                                if (back) ++backPixels;
                                // Each separable pass is a convex average. All contributing raw pixels
                                // are within a 7x7 footprint; zeros and the separated layer are excluded.
                                int x = j%w, y = j/w;
                                float low = r[j].x, high = low;
                                for (int sy=Mathf.Max(0,y-3); sy<=Mathf.Min(h-1,y+3); ++sy)
                                for (int sx=Mathf.Max(0,x-3); sx<=Mathf.Min(w-1,x+3); ++sx)
                                {
                                    float z = r[sy*w+sx].x;
                                    if (z <= 0 || (separated && (z > 3.5f) != back)) continue;
                                    low = Mathf.Min(low,z);
                                    high = Mathf.Max(high,z);
                                }
                                Require(a[j].x >= low-.0005f && a[j].x <= high+.0005f,c.Name+" bilateral mixed layers or background");
                            }
                            else
                            {
                                ++background;
                                Close(a[j].x,0,0,"invalid pixel was filled");
                                Close(a[j].y,0,.002f,"background color changed");
                                Close(r[j].z,r[j].w,.008f,"background depth changed");
                            }
                        }
                        if (separated) Require(backPixels > w, "Separate rear layer was invisible");
                        Require(background > w && (length == 0 ? covered == 0 : covered > w),c.Name+" unexpected coverage");
                        if (c.Name == "single rear plate") fullChordRed = v.z;
                        if (c.Name == "cut chord") Require(v.z > fullChordRed + .01f,"Longer optical path failed to attenuate red.");
                    }
                    record?.Invoke(string.Format(CultureInfo.InvariantCulture,
                        "surface case={0} size={1}x{2} front={3:R} thickness={4:R} cameraEye={5:R} opaqueEye={6:R} filtered={7:R} red={8:R} normalZ={9:R} mutationRejected={10}",
                        c.Name,w,h,m.x,m.y,m.z,m.w,v.x,v.z,v.w,c.Mutate));
                }
            }
            finally
            {
                FluidSurfaceFeature.Probe = null;
                FluidSurfaceFeature.View = oldView;
                if (probe.Camera) { probe.Camera.enabled = false; probe.Camera.targetTexture = null; }
                if (original) original.enabled = oldEnabled;
                probe.Positions?.Dispose(); probe.Velocities?.Dispose(); probe.Diagnostics?.Dispose();
                probe.Metrics?.Release(); probe.Appearance?.Release();
                FreeTarget(ref color); FreeTarget(ref metrics); FreeTarget(ref appearance);
                CoreUtils.Destroy(plateMaterial); CoreUtils.Destroy(plate); CoreUtils.Destroy(rig);
            }
        }
    }
}
