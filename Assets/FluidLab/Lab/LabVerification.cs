using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using UnityEngine;
using UnityEngine.Rendering;

namespace FluidLab
{
    [DefaultExecutionOrder(500)]
    public sealed class LabVerification : MonoBehaviour
    {
        public static Action<int> EditorDone;
        LabController lab;
        string output;
        string fault;
        string runId;
        readonly List<CaptureDigest> captures = new List<CaptureDigest>();
        bool running;
        FluidBenchmark.Stamp stamp;

        static string Arg(string key)
        {
            var argv = Environment.GetCommandLineArgs();
            int at = Array.IndexOf(argv,key);
            return at >= 0 && at+1 < argv.Length ? argv[at+1] : null;
        }

        void Start()
        {
            string mode = Arg("-fluidlab");
#if UNITY_EDITOR
            if (EditorDone != null || Environment.GetEnvironmentVariable("FLUIDLAB_EDITOR_CAPTURE") == "1") mode = "validate";
#endif
            if (mode == null) return;
            stamp = Application.isEditor
                ? new FluidBenchmark.Stamp { sha=Environment.GetEnvironmentVariable("FLUIDLAB_SHA"),
                    inputDigest=Environment.GetEnvironmentVariable("FLUIDLAB_DIGEST") }
                : JsonUtility.FromJson<FluidBenchmark.Stamp>(File.ReadAllText(Path.Combine(Application.streamingAssetsPath,"build-info.json")));
            if (stamp?.sha?.Length != 40 || stamp.inputDigest?.Length != 64)
                throw new InvalidDataException("Capture needs a source SHA and input digest.");
            if (mode != "bench" && mode != "validate") throw new ArgumentException("Unknown automation mode");
            runId = Environment.GetEnvironmentVariable("FLUIDLAB_RUN_ID") ?? Guid.NewGuid().ToString("N");
            Debug.Log("FluidLab invocation " + runId);
            running = true;
            output = Arg("-fluid-out") ?? Environment.GetEnvironmentVariable("FLUIDLAB_OUTPUT");
            Directory.CreateDirectory(output);
            Application.logMessageReceived += Log;
            Application.runInBackground = true;
            lab = GetComponent<LabController>();
            lab.Driver.Paused = true;
            lab.HidePanel = true;
            lab.InputEnabled = false;
            int count = int.Parse(Arg("-fluid-count") ?? "4096");
            StartCoroutine(Guard(mode == "bench" ? FluidBenchmark.Run(lab,count,output,runId) : Verify()));
        }

        void Log(string msg, string stack, LogType type)
        {
            if (type == LogType.Error || type == LogType.Assert || type == LogType.Exception) fault = msg + "\n" + stack;
        }

        IEnumerator Guard(IEnumerator sequence)
        {
            var pending = new Stack<IEnumerator>();
            pending.Push(sequence);
            while (pending.Count > 0)
            {
                object next = null;
                try
                {
                    if (fault != null) throw new InvalidOperationException(fault);
                    var top = pending.Peek();
                    if (!top.MoveNext()) { (top as IDisposable)?.Dispose(); pending.Pop(); continue; }
                    next = top.Current;
                    if (next is IEnumerator inner) { pending.Push(inner); continue; }
                }
                catch (Exception e)
                {
                    while (pending.Count > 0) (pending.Pop() as IDisposable)?.Dispose();
                    File.WriteAllText(Path.Combine(output,"failure.txt"),e.ToString());
                    Debug.LogError(e);
                    Finish(1);
                    yield break;
                }
                yield return next;
            }
            File.WriteAllText(Path.Combine(output,"complete.json"), JsonUtility.ToJson(new Completion {
                sha=stamp.sha,inputDigest=stamp.inputDigest,api=SystemInfo.graphicsDeviceType.ToString(),device=SystemInfo.graphicsDeviceName,
                editor=Application.unityVersion, environment=Application.isEditor ? "Editor" : "Player", runId=runId,
                target=Application.platform == RuntimePlatform.OSXPlayer ? "StandaloneOSX" :
                       Application.platform == RuntimePlatform.WindowsPlayer ? "StandaloneWindows64" : Application.platform.ToString(),
                configuration=Debug.isDebugBuild ? "Development" : "Release", captures=captures.ToArray() },true));
            Finish(0);
        }

        [Serializable] sealed class Completion
        {
            public string sha,inputDigest,api,device,editor,environment,runId,target,configuration;
            public CaptureDigest[] captures;
        }

        [Serializable] sealed class CaptureDigest { public string name,sha256; }

        void WriteCapture(string name, Texture2D image)
        {
            byte[] png = image.EncodeToPNG();
            string file = name + ".png";
            File.WriteAllBytes(Path.Combine(output,file),png);
            using (var hash = SHA256.Create())
                captures.Add(new CaptureDigest { name=file, sha256=BitConverter.ToString(hash.ComputeHash(png)).Replace("-","").ToLowerInvariant() });
        }

        void Finish(int code)
        {
            Application.logMessageReceived -= Log;
            running = false;
#if UNITY_EDITOR
            if (EditorDone != null) { EditorDone(code); return; }
#endif
            Application.Quit(code);
        }

        void OnDestroy() { if (running) Application.logMessageReceived -= Log; }

        static void Check(bool condition, string name)
        {
            if (!condition) throw new InvalidOperationException(name);
        }

        IEnumerator Verify()
        {
            Check(SystemInfo.graphicsDeviceType != GraphicsDeviceType.Null,"Null graphics device");
            yield return null;
            File.WriteAllText(Path.Combine(output,"compute.json"),JsonUtility.ToJson(ComputeProbe.Run(),true));
            File.WriteAllText(Path.Combine(output,"simulation.json"),SimulationValidation.Run());
            yield return FluidSurfaceValidation.Run(lab.LabCamera, line => File.AppendAllText(Path.Combine(output,"surface.txt"),line+"\n"));
            foreach (LabPreset preset in Enum.GetValues(typeof(LabPreset)))
            {
                lab.Select(preset,4096);
                var sim = lab.Driver;
                sim.Paused = true;
                if (preset == LabPreset.DamBreak) sim.OpenGate();
                if (preset == LabPreset.Stir) sim.SetObstacleTarget(new Vector3(-.65f,.24f,0));
                int ticks = preset == LabPreset.Inspect ? 0 : 42;
                for (int i=0; i<ticks; i++) { sim.StepOnce(); yield return null; }
                Check(sim.Tick == ticks,"Fixed tick / paused rendering");
                foreach (var view in preset == LabPreset.Inspect ? (FluidView[])Enum.GetValues(typeof(FluidView)) : new[]{FluidView.Water})
                {
                    FluidSurfaceFeature.View = view;
                    yield return null;
                    yield return Capture(preset+"-"+view);
                    Check(sim.Tick == ticks,"View change advanced simulation");
                }
            }
            var model = lab.Driver;
            lab.HidePanel = false;
            if (!Application.isEditor) yield return Capture("Inspect-controls");
            Vector3 priorCamera = lab.LabCamera.transform.position;
            Vector3 panelMouse = new Vector3(32,Screen.height-35,0);
            lab.RoutePointer(panelMouse,false,true,false,true,1);
            Check(!lab.PointerCaptured && lab.LabCamera.transform.position == priorCamera,"UI pointer capture");
            lab.HidePanel = true;
            foreach (ObstacleShape shape in Enum.GetValues(typeof(ObstacleShape)))
            {
                model.SetObstacleShape(shape);
                var p = lab.LabCamera.WorldToScreenPoint(model.ObstaclePosition);
                lab.RoutePointer(p,true,false,true,false,0);
                Check(lab.PointerCaptured,"Collider capture " + shape);
                Vector3 previous = model.ObstaclePosition;
                lab.RoutePointer(p+Vector3.left*80,false,false,true,false,0);
                model.StepOnce();
                Check(model.ObstaclePosition != previous && lab.LabCamera.transform.position == priorCamera,"Drag routing " + shape);
                lab.RoutePointer(p,false,false,false,false,0);
            }
            model.Paused = true;
            long priorTick = model.Tick;
            model.StepOnce();
            Check(model.Tick == priorTick+1,"Single Step");
            foreach (int n in new[]{16384,32768,4096})
            {
                lab.Select(LabPreset.Inspect,n);
                Check(model.Tick == 0 && model.Positions.count == n && model.DroppedTime == 0,"Reset and tier rebuild");
                model.StepOnce();
                yield return null;
            }
            if (!Application.isEditor)
            {
                model.Paused = true;
                FluidSurfaceFeature.View = FluidView.Water;
                var state = new ResizeEvidence { tick = model.Tick, beforeWidth = Screen.width, beforeHeight = Screen.height };
                Check(state.beforeWidth != 961 || state.beforeHeight != 573,"Native resize requires a size change");
                yield return CaptureWater("Resize-before",state.beforeWidth,state.beforeHeight,state.tick);
                Screen.SetResolution(961,573,FullScreenMode.Windowed);
                for (int i=0; i<120 && (Screen.width!=961 || Screen.height!=573); i++) yield return null;
                yield return CaptureWater("Resize",961,573,state.tick);
                state.afterWidth = Screen.width;
                state.afterHeight = Screen.height;
                state.view = FluidSurfaceFeature.View.ToString();
                File.WriteAllText(Path.Combine(output,"resize-water.json"),JsonUtility.ToJson(state,true));
            }
        }

        [Serializable] sealed class ResizeEvidence
        {
            public int beforeWidth, beforeHeight, afterWidth, afterHeight;
            public long tick;
            public string view;
        }

        IEnumerator CaptureWater(string name, int width, int height, long tick)
        {
            int waterFrame = -1;
            FluidSurfaceFeature.CompositeObserved = (view,w,h) =>
                waterFrame = view == FluidView.Water && w == width && h == height ? Time.frameCount : -1;
            try
            {
                yield return null;
                yield return Capture(name);
                Check(waterFrame == Time.frameCount && Screen.width == width && Screen.height == height &&
                    lab.Driver.Paused && lab.Driver.Tick == tick, "Missing paused Water composite at " + name);
            }
            finally { FluidSurfaceFeature.CompositeObserved = null; }
        }

        IEnumerator Capture(string name)
        {
            if (!Application.isEditor)
            {
                // Read the presented window after camera, URP and IMGUI have finished this frame.
                yield return new WaitForEndOfFrame();
                var previous = RenderTexture.active;
                var frame = new Texture2D(Screen.width,Screen.height,TextureFormat.RGB24,false);
                try
                {
                    RenderTexture.active = null;
                    frame.ReadPixels(new Rect(0,0,frame.width,frame.height),0,0);
                    frame.Apply();
                    WriteCapture(name,frame);
                }
                finally { RenderTexture.active = previous; Destroy(frame); }
                yield break;
            }
            // In batch Editor use a real Game Camera target without WaitForEndOfFrame.
            var camera = lab.LabCamera;
            var old = camera.targetTexture;
            var rt = RenderTexture.GetTemporary(Math.Max(1,camera.pixelWidth),Math.Max(1,camera.pixelHeight),24,RenderTextureFormat.ARGB32);
            var active = RenderTexture.active;
            Texture2D pixels = null;
            try
            {
                camera.targetTexture = rt;
                yield return null;
                yield return null;
                RenderTexture.active = rt;
                pixels = new Texture2D(rt.width,rt.height,TextureFormat.RGB24,false);
                pixels.ReadPixels(new Rect(0,0,rt.width,rt.height),0,0);
                pixels.Apply();
                WriteCapture(name,pixels);
            }
            finally
            {
                camera.targetTexture = old;
                RenderTexture.active = active;
                if (pixels) Destroy(pixels);
                RenderTexture.ReleaseTemporary(rt);
            }
        }
    }
}
