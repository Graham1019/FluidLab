using System;
using Unity.Profiling;
using UnityEngine;

namespace FluidLab
{
    internal sealed class ParticleSystemGpu : IDisposable
    {
        internal readonly GpuStorage Storage = new GpuStorage();
        internal readonly FluidParameters Model;
        internal readonly int Count;
        internal readonly GpuGrid Grid;
        internal GraphicsBuffer Positions { get; private set; }
        internal readonly GraphicsBuffer Velocity, Diagnostics, Delta, Events;
        GraphicsBuffer workA, workB;
        readonly ComputeShader motion, constraints;
        readonly Kernel predict, correct, velocity, density, delta, matrix;
        static readonly ProfilerMarker GridMarker = new ProfilerMarker("FluidLab.Neighborhood");
        static readonly ProfilerMarker ConstraintMarker = new ProfilerMarker("FluidLab.Constraints");

        internal ParticleSystemGpu(FluidParameters model, Vector4[] points)
        {
            Count = points.Length;
            Model = model;
            try
            {
                Positions = Stream(); workA = Stream(); workB = Stream();
                Velocity = Stream(); Diagnostics = Stream(); Delta = Stream();
                Events = Storage.Allocate(4, 4);
                Grid = new GpuGrid(Storage, model, Count, Events);
                Positions.SetData(points);
                motion = Resources.Load<ComputeShader>("FluidLab/Simulation/Motion");
                constraints = Resources.Load<ComputeShader>("FluidLab/Simulation/Constraints");
                predict = new Kernel(motion, "Predict"); correct = new Kernel(motion, "ApplyCorrection");
                velocity = new Kernel(motion, "CommitVelocity"); density = new Kernel(constraints, "DensityLambda");
                delta = new Kernel(constraints, "ComputeDelta"); matrix = new Kernel(constraints, "NeighborMatrix");
                Evaluate(Positions, model.pressure, false);
            }
            catch { Dispose(); throw; }
        }

        GraphicsBuffer Stream() => Storage.Allocate(Count, 16);

        internal void ConfigureMotion(float dt, float gravity, Vector3 obstacle, ObstacleShape shape, float gate, bool hasGate, Vector3 obstacleTravel = default)
        {
            motion.SetInt("_Count", Count); motion.SetInt("_Shape", (int)shape); motion.SetInt("_GateEnabled", hasGate ? 1 : 0);
            motion.SetFloat("_Dt", dt); motion.SetFloat("_Gravity", gravity);
            motion.SetVector("_Min", FluidParameters.Min); motion.SetVector("_Max", FluidParameters.Max);
            motion.SetFloat("_Radius", Model.radius); motion.SetFloat("_H", Model.h);
            motion.SetVector("_Obstacle", obstacle); motion.SetFloat("_ObstacleRadius", FluidParameters.SphereRadius);
            motion.SetVector("_HalfBox", FluidParameters.HalfBox);
            motion.SetVector("_ObstacleTravel", obstacleTravel);
            motion.SetFloat("_GateX", FluidParameters.GateX); motion.SetFloat("_GateHalf", FluidParameters.GateHalf);
            motion.SetFloat("_GateBottom", gate);
        }

        void MotionPass(Kernel kernel, GraphicsBuffer from, GraphicsBuffer other, GraphicsBuffer to, bool project)
        {
            kernel.Bind("_Source", from); kernel.Bind("_Other", other); kernel.Bind("_Output", to);
            if (project) kernel.Bind("_Events", Events);
            kernel.Run(Count);
        }

        internal void Substep(int iterations, bool publishDiagnostics)
        {
            var read = workA;
            var write = workB;
            MotionPass(predict, Positions, Velocity, read, true);
            for (int i = 0; i < iterations; i++)
            {
                Evaluate(read, Model.pressure, true);
                MotionPass(correct, read, Delta, write, true);
                (read, write) = (write, read);
            }
            MotionPass(velocity, Positions, read, Velocity, false);
            workA = Positions;
            Positions = read;
            workB = write;
            if (publishDiagnostics) Evaluate(Positions, Model.pressure, false);
        }

        internal void Evaluate(GraphicsBuffer positions, float pressure, bool needDelta)
        {
            using (GridMarker.Auto()) Grid.Build(positions);
            using (ConstraintMarker.Auto())
            {
                GpuGrid.Geometry(constraints, Model);
                constraints.SetInt("_Count", Count);
                float h = Model.h;
                constraints.SetFloat("_Poly", 315f / (64f * Mathf.PI * h*h*h));
                constraints.SetFloat("_Spiky", -45f / (Mathf.PI * h*h*h*h));
                constraints.SetFloat("_InvH2", 1/(h*h));
                constraints.SetFloat("_Volume", Model.volume); constraints.SetFloat("_Epsilon", Model.epsilon);
                constraints.SetFloat("_K", pressure); constraints.SetFloat("_InvWq", Model.invWq);
                NeighborhoodInputs(density, positions);
                density.Bind("_Data", Diagnostics);
                density.Run(Count);
                if (!needDelta) return;
                NeighborhoodInputs(delta, positions);
                delta.Bind("_State", Diagnostics); delta.Bind("_Delta", Delta);
                delta.Run(Count);
            }
        }

        void NeighborhoodInputs(Kernel kernel, GraphicsBuffer positions)
        {
            kernel.Bind("_Positions", positions); kernel.Bind("_Offsets", Grid.Offsets); kernel.Bind("_Ids", Grid.Ids);
        }

        internal void ReadNeighborMatrix(GraphicsBuffer output)
        {
            NeighborhoodInputs(matrix, Positions);
            matrix.Bind("_Matrix", output);
            matrix.Run(Count);
        }

        public void Dispose() => Storage.Dispose();
    }
}
