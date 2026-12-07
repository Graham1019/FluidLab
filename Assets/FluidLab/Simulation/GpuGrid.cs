using System;
using System.Collections.Generic;
using UnityEngine;

namespace FluidLab
{
    // Every allocation is registered before initialization so a failed reset can unwind.
    internal sealed class GpuStorage : IDisposable
    {
        readonly List<GraphicsBuffer> buffers = new List<GraphicsBuffer>();
        internal long Bytes { get; private set; }
        internal GraphicsBuffer Allocate(int count, int stride)
        {
            long bytes = checked((long)count * stride);
            if (count < 1 || bytes > SystemInfo.maxGraphicsBufferSize)
                throw new ArgumentOutOfRangeException(nameof(count), $"GPU allocation {bytes} bytes.");
            var buffer = new GraphicsBuffer(GraphicsBuffer.Target.Structured, count, stride);
            buffers.Add(buffer);
            Bytes = checked(Bytes + bytes);
            if (stride == 4) buffer.SetData(new uint[count]);
            else if (stride == 16) buffer.SetData(new Vector4[count]);
            else throw new ArgumentException("Unsupported particle stream stride.");
            return buffer;
        }

        public void Dispose() { foreach (var buffer in buffers) buffer.Dispose(); buffers.Clear(); Bytes = 0; }
    }

    internal readonly struct Kernel
    {
        internal readonly ComputeShader Shader;
        internal readonly int Id, Width;

        internal Kernel(ComputeShader shader, string name)
        {
            Shader = shader;
            Id = shader.FindKernel(name);
            shader.GetKernelThreadGroupSizes(Id, out uint width, out uint height, out uint depth);
            if (width == 0 || height != 1 || depth != 1) throw new InvalidOperationException("Expected 1D kernel: " + name);
            Width = checked((int)width);
        }

        internal void Bind(string name, GraphicsBuffer buffer) => Shader.SetBuffer(Id, name, buffer);
        internal void Run(int items) => Shader.Dispatch(Id, checked((items + Width - 1) / Width), 1, 1);
    }

    internal sealed class GpuGrid
    {
        internal readonly GraphicsBuffer Offsets, Ids;
        readonly GraphicsBuffer counts, cursors, events;
        readonly int particles, cells;
        readonly ComputeShader shader;
        readonly Kernel clear, count, scan, add, close, scatter;
        readonly List<Level> levels = new List<Level>();
        readonly FluidParameters model;
        sealed class Level
        {
            internal int length;
            internal GraphicsBuffer input, prefix, totals;
        }

        internal GpuGrid(GpuStorage storage, FluidParameters settings, int n, GraphicsBuffer issues)
        {
            model = settings;
            particles = n;
            cells = settings.cells;
            events = issues;
            shader = Resources.Load<ComputeShader>("FluidLab/Simulation/Grid");
            clear = new Kernel(shader, "Clear"); count = new Kernel(shader, "Count");
            scan = new Kernel(shader, "ScanBlock"); add = new Kernel(shader, "AddBases");
            close = new Kernel(shader, "CloseOffsets"); scatter = new Kernel(shader, "Scatter");
            if (scan.Width != 128) throw new InvalidOperationException("Scan tree width mismatch.");
            counts = storage.Allocate(cells, 4);
            cursors = storage.Allocate(cells, 4);
            Ids = storage.Allocate(n, 4);
            Offsets = storage.Allocate(checked(cells + 1), 4);
            int length = cells;
            var input = counts;
            do
            {
                int groups = checked((length + scan.Width - 1) / scan.Width);
                var totals = storage.Allocate(groups, 4);
                levels.Add(new Level { length = length, input = input, totals = totals,
                    prefix = levels.Count == 0 ? Offsets : storage.Allocate(length, 4) });
                length = groups;
                input = totals;
            } while (length > 1);
        }

        internal static void Geometry(ComputeShader program, FluidParameters model)
        {
            program.SetVector("_Min", FluidParameters.Min);
            program.SetVector("_Max", FluidParameters.Max);
            program.SetFloat("_H", model.h);
            program.SetInts("_Dims", model.dims.x, model.dims.y, model.dims.z);
        }

        internal void Build(GraphicsBuffer positions)
        {
            Geometry(shader, model);
            shader.SetInt("_Count", particles);
            shader.SetInt("_Cells", cells);
            clear.Bind("_Counts", counts); clear.Bind("_Cursors", cursors);
            clear.Run(cells);
            count.Bind("_Positions", positions); count.Bind("_Counts", counts); count.Bind("_Events", events);
            count.Run(particles);
            foreach (var level in levels)
            {
                shader.SetInt("_Length", level.length);
                scan.Bind("_Input", level.input); scan.Bind("_Prefix", level.prefix); scan.Bind("_Totals", level.totals);
                scan.Run(level.length);
            }
            for (int l = levels.Count - 2; l >= 0; l--)
            {
                var level = levels[l];
                shader.SetInt("_Length", level.length);
                add.Bind("_Prefix", level.prefix); add.Bind("_Bases", levels[l+1].prefix);
                add.Run(level.length);
            }
            close.Bind("_Prefix", Offsets); close.Bind("_Input", counts); close.Run(1);
            scatter.Bind("_Positions", positions); scatter.Bind("_Cursors", cursors); scatter.Bind("_Offsets", Offsets);
            scatter.Bind("_Ids", Ids); scatter.Bind("_Events", events);
            scatter.Run(particles);
        }
    }
}
