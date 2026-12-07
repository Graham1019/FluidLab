using System;
using UnityEngine;
using UnityEngine.Rendering;

namespace FluidLab
{
    [DisallowMultipleComponent]
    public sealed class SimulationDriver : MonoBehaviour
    {
        public static SimulationDriver Active { get; private set; }
        public GraphicsBuffer Positions => system?.Positions;
        public GraphicsBuffer Velocities => system?.Velocity;
        public GraphicsBuffer Diagnostics => system?.Diagnostics;
        public int ParticleCount => system?.Count ?? 0;
        public long BufferBytes => system?.Storage.Bytes ?? 0;
        public float Spacing => system?.Model.spacing ?? 0;
        public float Radius => system?.Model.radius ?? 0;
        public float SupportRadius => system?.Model.h ?? 0;
        public Vector3 TankMin => FluidParameters.Min;
        public Vector3 TankMax => FluidParameters.Max;
        public Vector3 ObstaclePosition { get; private set; }
        public Vector3 ObstacleTarget { get; private set; }
        public Vector3 ObstacleHalfSize => FluidParameters.HalfBox;
        public float ObstacleRadius => FluidParameters.SphereRadius;
        public float GateX => FluidParameters.GateX;
        public float GateBottom { get; private set; }
        public float GateHalfWidth => FluidParameters.GateHalf;
        public LabPreset Preset { get; private set; }
        public ObstacleShape Shape { get; private set; }
        public long Tick { get; private set; }
        public double DroppedTime => clock.Dropped;
        public bool Paused { get; set; }
        public int Iterations { get => iterations; set => iterations = Mathf.Clamp(value, 1, 8); }
        public float GravityScale { get => gravityScale; set => gravityScale = Mathf.Clamp(value, 0, 2); }
        public bool StatisticsReadbackEnabled { get; set; } = true;
        public uint InvalidGridInputs { get; private set; }
        public uint InvalidPositions { get; private set; }
        public uint ScatterErrors { get; private set; }
        public uint SafetyClamps { get; private set; }
        public long DragLimitedSubsteps { get; private set; }
        public string Issue { get; private set; }
        public bool GateOpening { get; private set; }

        readonly FixedTickClock clock = new FixedTickClock();
        ParticleSystemGpu system;
        int iterations;
        float gravityScale;
        AsyncGPUReadbackRequest counters;
        bool waiting;
        float nextPoll;

        void OnEnable()
        {
            if (Active != null && Active != this) throw new InvalidOperationException("Only one FluidLab simulation may run.");
            Active = this;
            try { ResetSimulation(LabPreset.DamBreak, 4096); }
            catch (Exception ex) { Issue = ex.Message; Debug.LogException(ex, this); }
        }

        void OnDisable()
        {
            if (Active == this) Active = null;
            Drain();
            system?.Dispose();
            system = null;
        }

        public void ResetSimulation(LabPreset preset, int count)
        {
            if (!SystemInfo.supportsComputeShaders || SystemInfo.graphicsDeviceType == GraphicsDeviceType.Null)
                throw new NotSupportedException("FluidLab requires a real graphics device with Compute support.");
            if (!Enum.IsDefined(typeof(LabPreset), preset)) throw new ArgumentOutOfRangeException(nameof(preset));
            var model = new FluidParameters(count);
            // Prepare the replacement before dropping the previously published generation.
            var next = new ParticleSystemGpu(model, model.Seed(count, preset));
            Drain();
            system?.Dispose();
            system = next;
            clock.Reset();
            Tick = DragLimitedSubsteps = 0;
            InvalidGridInputs = InvalidPositions = ScatterErrors = SafetyClamps = 0;
            Iterations = 3;
            GravityScale = 1;
            Preset = preset;
            Paused = preset == LabPreset.Inspect;
            Shape = ObstacleShape.Sphere;
            ObstaclePosition = ObstacleTarget = preset == LabPreset.DamBreak
                ? new Vector3(.62f, .30f, 0) : new Vector3(.98f, .32f, 0);
            GateOpening = false;
            GateBottom = 0;
            nextPoll = Time.unscaledTime + 1;
            Issue = null;
        }

        public void OpenGate() { if (Preset == LabPreset.DamBreak) GateOpening = true; }

        public void SetObstacleShape(ObstacleShape shape)
        {
            if (!Enum.IsDefined(typeof(ObstacleShape), shape)) throw new ArgumentOutOfRangeException(nameof(shape));
            Shape = shape;
            // The new collider exists immediately, even when paused. Only repair the
            // center's wall clearance here; the drag target still advances in StepOnce.
            ObstaclePosition = ClampObstacleCenter(ObstaclePosition);
            ObstacleTarget = ClampObstacleCenter(ObstacleTarget);
        }

        public void SetObstacleTarget(Vector3 target)
        {
            if (!float.IsFinite(target.x) || !float.IsFinite(target.y) || !float.IsFinite(target.z)) return;
            ObstacleTarget = ClampObstacleCenter(target);
        }

        Vector3 ClampObstacleCenter(Vector3 center)
        {
            // Leave enough room for the projected surface particle between the obstacle and each wall.
            Vector3 extent = Shape == ObstacleShape.Box ? ObstacleHalfSize : Vector3.one * ObstacleRadius;
            Vector3 margin = extent + Vector3.one * (2 * Radius + .001f);
            Vector3 low = TankMin + margin, high = TankMax - margin;
            if (Preset == LabPreset.DamBreak) low.x = Mathf.Max(low.x, GateX + GateHalfWidth + margin.x);
            return Vector3.Min(high, Vector3.Max(low, center));
        }

        void Update()
        {
            if (system == null) return;
            if (!Paused)
            {
                int ticks = clock.Consume(Time.unscaledDeltaTime);
                for (int i = 0; i < ticks; i++) StepOnce();
            }
            PollCounters();
        }

        public void StepOnce()
        {
            if (system == null) throw new InvalidOperationException(Issue ?? "Simulation is disabled.");
            const float dt = (float)(FluidParameters.TickSeconds / FluidParameters.Substeps);
            for (int s = 0; s < FluidParameters.Substeps; s++)
            {
                float maxTravel = .25f * Spacing;
                if ((ObstacleTarget - ObstaclePosition).sqrMagnitude > maxTravel * maxTravel) DragLimitedSubsteps++;
                var previousObstacle = ObstaclePosition;
                ObstaclePosition = Vector3.MoveTowards(ObstaclePosition, ObstacleTarget, maxTravel);
                if (GateOpening) GateBottom = Mathf.MoveTowards(GateBottom, TankMax.y + 2*Radius, Mathf.Min(1.5f * dt, maxTravel));
                system.ConfigureMotion(dt, -9.81f * GravityScale, ObstaclePosition, Shape, GateBottom,
                    Preset == LabPreset.DamBreak, ObstaclePosition - previousObstacle);
                system.Substep(Iterations, s == FluidParameters.Substeps - 1);
            }
            Tick++;
        }

        // Only the four integer health counters are sampled in interactive mode.
        void PollCounters()
        {
            if (waiting && counters.done)
            {
                waiting = false;
                if (counters.hasError) Issue = "GPU diagnostic counter readback failed.";
                else
                {
                    var n = counters.GetData<uint>();
                    InvalidGridInputs = n[0]; InvalidPositions = n[1]; ScatterErrors = n[2]; SafetyClamps = n[3];
                    if (n[0] != 0 || n[1] != 0 || n[2] != 0)
                        Issue = $"GPU diagnostics: outside grid {n[0]}, invalid position {n[1]}, scatter overflow {n[2]}";
                }
            }
            if (waiting || !StatisticsReadbackEnabled || !SystemInfo.supportsAsyncGPUReadback || Time.unscaledTime < nextPoll) return;
            nextPoll = Time.unscaledTime + 1;
            counters = AsyncGPUReadback.Request(system.Events);
            waiting = true;
        }

        void Drain()
        {
            if (waiting && !counters.done) counters.WaitForCompletion();
            waiting = false;
        }
    }
}
