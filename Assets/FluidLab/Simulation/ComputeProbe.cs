using System;
using UnityEngine;
using UnityEngine.Rendering;

namespace FluidLab
{
    public static class ComputeProbe
    {
        [Serializable] public sealed class Result
        {
            public string api, device;
            public bool asynchronousReadbackSupported;
            public int count, groupWidth;
            public uint first, last, tailGuard;
        }

        public static Result Run()
        {
            if (SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null || !SystemInfo.supportsComputeShaders)
                throw new NotSupportedException("A real Compute-capable graphics device is required.");
            var shader = Resources.Load<ComputeShader>("FluidLab/Simulation/Probe");
            int kernel = shader.FindKernel("TransformIds");
            shader.GetKernelThreadGroupSizes(kernel, out var width, out var height, out var depth);
            if (width == 0 || height != 1 || depth != 1) throw new InvalidOperationException("Unexpected probe group.");
            const int count = 67;
            // Typed 16-byte records exercise the same stride used by particle streams.
            var records = new UInt4[count + 1];
            for (int i = 0; i < records.Length; i++) records[i] = new UInt4((uint)i, 0, 100, 0xABCD);
            using (var buffer = new GraphicsBuffer(GraphicsBuffer.Target.Structured, records.Length, 16))
            {
                buffer.SetData(records);
                shader.SetInt("_Count", count);
                shader.SetBuffer(kernel, "_Probe", buffer);
                shader.Dispatch(kernel, (count + (int)width - 1) / (int)width, 1, 1);
                buffer.GetData(records);
            }
            for (int i = 0; i < count; i++)
                if (records[i].x != 3 * i + 7 || records[i].y != i || records[i].z != (100u ^ 255u) || records[i].w != 0xABCD)
                    throw new InvalidOperationException($"Compute probe differs at id {i}.");
            var guard = records[count];
            if (guard.x != count || guard.y != 0 || guard.z != 100 || guard.w != 0xABCD)
                throw new InvalidOperationException("Tail guard was overwritten.");
            return new Result { api = SystemInfo.graphicsDeviceType.ToString(), device = SystemInfo.graphicsDeviceName,
                asynchronousReadbackSupported = SystemInfo.supportsAsyncGPUReadback, count = count,
                groupWidth = (int)width, first = records[0].x, last = records[count-1].x, tailGuard = guard.x };
        }

        [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)]
        struct UInt4
        {
            public uint x, y, z, w;
            public UInt4(uint x, uint y, uint z, uint w) { this.x=x; this.y=y; this.z=z; this.w=w; }
        }
    }
}
