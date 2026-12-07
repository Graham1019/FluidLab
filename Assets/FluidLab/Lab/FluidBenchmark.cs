using System;
using System.Collections;
using System.IO;
using UnityEngine;
using UnityEngine.Rendering;

namespace FluidLab
{
    public static class FluidBenchmark
    {
        [Serializable]
        public sealed class Stamp
        {
            public string sha, editor, urp, target, configuration, inputDigest;
        }

        [Serializable]
        public struct Sample
        {
            public long tick;
            public double wallMs, cpuSubmitMs;
            // The latest completed timing can lag delivery by multiple frames.
            public ulong timingTimestamp;
            public double cpuFrameMs, mainThreadMs, renderThreadMs, gpuFrameMs;
        }

        [Serializable]
        public sealed class Round
        {
            public int round, particles, warmTicks, sampleTicks, width, height, iterations, substeps;
            public long allocatedBufferBytes;
            public double tickSeconds, warmSeconds, sampleSeconds;
            public string api, gpu, os, preset, view, stageGpuTimings, runId;
            public Vector3 cameraPosition, cameraEuler;
            public bool timingManagerEnabled, supportsGpuRecorder, development;
            public Stamp build;
            public Sample[] samples;
        }

        static int TickBudget(string variable, int fallback)
        {
            string value = Environment.GetEnvironmentVariable(variable);
            if (string.IsNullOrEmpty(value)) return fallback;
            if (!int.TryParse(value, out int n) || n < 64 || n > 65536)
                throw new ArgumentOutOfRangeException(variable);
            return n;
        }

        public static IEnumerator Run(LabController lab, int count, string output, string runId)
        {
            if (Application.isEditor || Debug.isDebugBuild || SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null)
                throw new InvalidOperationException("Benchmark requires a non-Development graphical Player.");
            var build = JsonUtility.FromJson<Stamp>(File.ReadAllText(Path.Combine(Application.streamingAssetsPath, "build-info.json")));
            if (build == null || build.configuration != "Release" || string.IsNullOrEmpty(build.sha))
                throw new InvalidDataException("Missing release Player identity.");
            int warm = TickBudget("FLUIDLAB_WARM_TICKS", 360);
            int sample = TickBudget("FLUIDLAB_SAMPLE_TICKS", 900);
            lab.HidePanel = true;
            lab.InputEnabled = false;
            lab.Driver.StatisticsReadbackEnabled = false;
            QualitySettings.vSyncCount = 0;
            Application.targetFrameRate = -1;
            Application.runInBackground = true;
            var timings = new FrameTiming[1];
            Directory.CreateDirectory(output);

            for (int round = 1; round <= 3; ++round)
            {
                lab.Select(LabPreset.DamBreak, count);
                lab.Driver.Paused = true;
                lab.Driver.OpenGate();
                // Exclude the setup frame and any allocation from the timed loop.
                var measurements = new Sample[sample];
                yield return null;
                var cam = lab.LabCamera;
                var result = new Round
                {
                    runId = runId, round = round, particles = count, warmTicks = warm, sampleTicks = sample,
                    iterations = lab.Driver.Iterations, substeps = FluidParameters.Substeps,
                    tickSeconds = FluidParameters.TickSeconds,
                    width = cam.scaledPixelWidth, height = cam.scaledPixelHeight,
                    allocatedBufferBytes = lab.Driver.BufferBytes, preset = lab.Driver.Preset.ToString(),
                    view = FluidSurfaceFeature.View.ToString(), cameraPosition = cam.transform.position,
                    cameraEuler = cam.transform.eulerAngles, timingManagerEnabled = FrameTimingManager.IsFeatureEnabled(),
                    supportsGpuRecorder = SystemInfo.supportsGpuRecorder, api = SystemInfo.graphicsDeviceType.ToString(),
                    gpu = SystemInfo.graphicsDeviceName, os = SystemInfo.operatingSystem, stageGpuTimings = "unavailable",
                    development = Debug.isDebugBuild, build = build, samples = measurements
                };
                double start = Time.realtimeSinceStartupAsDouble;
                for (int i = 0; i < warm; ++i)
                {
                    lab.Driver.StepOnce();
                    yield return null;
                }
                result.warmSeconds = Time.realtimeSinceStartupAsDouble - start;
                ulong last = 0;
                if (result.timingManagerEnabled && FrameTimingManager.GetLatestTimings(1, timings) != 0)
                    last = timings[0].frameStartTimestamp;
                double windowStart = Time.realtimeSinceStartupAsDouble;
                double previous = windowStart;
                for (int i = 0; i < sample; ++i)
                {
                    double beforeStep = Time.realtimeSinceStartupAsDouble;
                    lab.Driver.StepOnce();
                    double submit = (Time.realtimeSinceStartupAsDouble - beforeStep) * 1000;
                    if (result.timingManagerEnabled) FrameTimingManager.CaptureFrameTimings();
                    yield return null;
                    double now = Time.realtimeSinceStartupAsDouble;
                    var row = new Sample { tick = lab.Driver.Tick, wallMs = (now-previous)*1000, cpuSubmitMs = submit };
                    previous = now;
                    // Ignore the initial delivery lag. Only distinct nonzero timestamped records enter CPU/GPU stats.
                    if (i >= 16 && result.timingManagerEnabled && FrameTimingManager.GetLatestTimings(1, timings) > 0)
                    {
                        var t = timings[0];
                        if (t.frameStartTimestamp > last)
                        {
                            last = t.frameStartTimestamp;
                            row.timingTimestamp = last;
                            row.cpuFrameMs = t.cpuFrameTime;
                            row.mainThreadMs = t.cpuMainThreadFrameTime;
                            row.renderThreadMs = t.cpuRenderThreadFrameTime;
                            row.gpuFrameMs = t.gpuFrameTime;
                        }
                    }
                    measurements[i] = row;
                }
                result.sampleSeconds = previous - windowStart;
                if (cam.scaledPixelWidth != result.width || cam.scaledPixelHeight != result.height ||
                    lab.Driver.Tick != warm + sample)
                    throw new InvalidOperationException("Frame geometry or fixed tick schedule changed during timing.");
                File.WriteAllText(Path.Combine(output, $"round-{round}.json"), JsonUtility.ToJson(result));
            }
        }
    }
}
