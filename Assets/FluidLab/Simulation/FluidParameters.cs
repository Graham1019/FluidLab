using System;
using UnityEngine;

namespace FluidLab
{
    public enum LabPreset { DamBreak, Stir, Inspect }
    public enum ObstacleShape { Sphere, Box }

    internal sealed class FluidParameters
    {
        internal static readonly Vector3 Min = new Vector3(-1.6f, 0, -.8f);
        internal static readonly Vector3 Max = new Vector3(1.6f, 1.8f, .8f);
        internal static readonly Vector3 HalfBox = new Vector3(.18f, .21f, .17f);
        internal const float SphereRadius = .18f, GateX = -.12f, GateHalf = .035f;
        internal const double TickSeconds = 1.0 / 60.0;
        internal const int Substeps = 2;
        internal const float Density = 1000;
        internal readonly float spacing, h, radius, volume, epsilon, pressure, invWq;
        internal readonly Vector3Int dims;
        internal readonly int cells;

        internal FluidParameters(int tier)
        {
            if (tier != 4096 && tier != 16384 && tier != 32768) throw new ArgumentOutOfRangeException(nameof(tier));
            spacing = .06f * Mathf.Pow(4096f / tier, 1f / 3f);
            radius = .45f * spacing;
            h = 2 * spacing;
            double sum = 0;
            for (int z = -2; z <= 2; z++)
            for (int y = -2; y <= 2; y++)
            for (int x = -2; x <= 2; x++)
                sum += Poly6((x*x + y*y + z*z) * (double)spacing * spacing, h);
            volume = (float)(1 / sum);
            epsilon = .1f / (h * h);
            pressure = .0001f * h * h;
            invWq = (float)(1 / Poly6(.09 * h * h, h));
            var size = Max - Min;
            dims = new Vector3Int(Mathf.CeilToInt(size.x/h), Mathf.CeilToInt(size.y/h), Mathf.CeilToInt(size.z/h));
            long capacity = checked((long)dims.x * dims.y * dims.z);
            if (capacity < 1 || capacity >= int.MaxValue) throw new ArgumentOutOfRangeException(nameof(capacity));
            cells = (int)capacity;
        }

        static double Poly6(double squared, double support)
        {
            double t = 1 - squared / (support * support);
            return t <= 0 ? 0 : 315.0 / (64 * Math.PI * support * support * support) * t * t * t;
        }

        internal Vector4[] Seed(int count, LabPreset preset)
        {
            double n = Math.Pow(count, 1.0/3);
            bool dam = preset == LabPreset.DamBreak;
            int nx = (int)Math.Round(n * (dam ? 1 : 1.75)), nz = (int)Math.Round(n * (dam ? 1 : 1.25));
            float x0 = dam ? Min.x + .10f : -.95f;
            float z0 = -(nz - 1) * spacing * .5f;
            var points = new Vector4[count];
            for (int i = 0; i < count; i++)
                points[i] = new Vector4(x0 + i % nx * spacing, radius + i / (nx * nz) * spacing,
                    z0 + i / nx % nz * spacing, 1);
            return points;
        }
    }

    internal sealed class FixedTickClock
    {
        const int MaxCatchUp = 4;
        internal double Dropped { get; private set; }
        double remainder;

        internal int Consume(double seconds)
        {
            if (seconds < 0 || double.IsNaN(seconds) || double.IsInfinity(seconds))
                throw new ArgumentOutOfRangeException(nameof(seconds));
            double total = remainder + seconds;
            double whole = Math.Floor(total / FluidParameters.TickSeconds);
            remainder = total - whole * FluidParameters.TickSeconds;
            int ticks = (int)Math.Min(whole, MaxCatchUp);
            Dropped += (whole - ticks) * FluidParameters.TickSeconds;
            return ticks;
        }

        internal void Reset() { remainder = 0; Dropped = 0; }
    }
}
