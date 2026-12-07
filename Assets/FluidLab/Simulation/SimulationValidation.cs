using System;
using UnityEngine;

namespace FluidLab
{
    /// <summary>Explicit, blocking validation. Never called by the interactive simulation loop.</summary>
    public static class SimulationValidation
    {
        [Serializable] sealed class Expected
        {
            public float[] rho = Array.Empty<float>(), lambda = Array.Empty<float>();
            public Vector3[] delta = Array.Empty<Vector3>();
        }

        [Serializable] sealed class Fixture
        {
            public Vector3[] positions = Array.Empty<Vector3>();
            public Expected on = new Expected(), off = new Expected();
        }
        [Serializable] public sealed class Report
        {
            public ComputeProbe.Result probe;
            public int sweptObstacleChecks;
            public int gridCases, maximumGridCells, denseCaseParticles, checkedNeighborPairs, crossedCellIds;
            public float gravityFinalY, gravityFinalVy, maxDensityErrorKg, maxLambdaErrorM2, maxDeltaErrorM;
            public float pressureDeltaDifferenceM, compressionBefore, compressionAfter;
            public int stabilityParticles, stabilityTicks, stabilitySamples, peakDownstreamAfterOpening;
            public float maxSpeed, positiveCompressionMean, positiveCompressionP95, nearFloorFraction;
            public uint correctionClamps;
        }

        public static string Run()
        {
            var report = new Report { probe = ComputeProbe.Run() };
            var model = new FluidParameters(4096);
            RunMotion(model, report);
            RunGrid(model, report);
            RunGrid(new FluidParameters(32768), report);
            RunPbf(model, report);
            RunCompression(model, report);
            RunStability(model, report);
            return JsonUtility.ToJson(report, true);
        }

        static void Require(bool test, string message)
        {
            if (!test) throw new InvalidOperationException("GPU verification failed: " + message);
        }

        static Vector4 Point(Vector3 position) => new Vector4(position.x, position.y, position.z, 1);

        static Vector4[] Read(GraphicsBuffer buffer)
        {
            var data = new Vector4[buffer.count];
            buffer.GetData(data);
            return data;
        }

        static uint[] ReadInts(GraphicsBuffer buffer)
        {
            var data = new uint[buffer.count];
            buffer.GetData(data);
            return data;
        }

        static void RunMotion(FluidParameters model, Report report)
        {
            const float dt = 1f / 120;
            var start = new Vector3(0, 1.6f, 0);
            using (var state = new ParticleSystemGpu(model, new [] { Point(start) }))
            {
                state.ConfigureMotion(dt, -9.81f, new Vector3(1, .3f, 0), ObstacleShape.Sphere, 0, false);
                for (int i = 0; i < 40; i++) state.Substep(1, false);
                report.gravityFinalY = Read(state.Positions)[0].y;
                report.gravityFinalVy = Read(state.Velocity)[0].y;
                Require(Math.Abs(report.gravityFinalY - (1.6 - 9.81 * dt*dt*40*41/2)) < .0002, "gravity position");
                Require(Math.Abs(report.gravityFinalVy + 9.81 * dt*40) < .001, "gravity velocity");
            }

            // Deliberately jump across both faces within one 32K substep.
            var fine = new FluidParameters(32768);
            var gatePoints = new[] {
                Point(new Vector3(-.4f,.7f,0)), Point(new Vector3(.2f,.7f,0)),
                Point(new Vector3(-.4f,.2f,0)), Point(new Vector3(FluidParameters.GateX,.2f,0))
            };
            using (var state = new ParticleSystemGpu(fine, gatePoints))
            {
                state.Velocity.SetData(new[] { new Vector4(80,0,0,0), new Vector4(-80,0,0,0),
                    new Vector4(80,0,0,0), new Vector4(0,80,0,0) });
                state.ConfigureMotion(dt, 0, new Vector3(1,.3f,0), ObstacleShape.Sphere, .45f, true);
                state.Substep(0, false);
                var p = Read(state.Positions);
                Require(Mathf.Abs(p[0].x - (FluidParameters.GateX-FluidParameters.GateHalf-fine.radius)) < 2e-6f, "left gate sweep");
                Require(Mathf.Abs(p[1].x - (FluidParameters.GateX+FluidParameters.GateHalf+fine.radius)) < 2e-6f, "right gate sweep");
                Require(Mathf.Abs(p[2].x - (-.4f+80*dt)) < 2e-6f, "open aperture");
                Require(Mathf.Abs(p[3].y - (.45f-fine.radius)) < 2e-6f, "gate underside sweep");
            }

            var center = new Vector3(.6f, .5f, 0);
            foreach (ObstacleShape shape in Enum.GetValues(typeof(ObstacleShape)))
            using (var state = new ParticleSystemGpu(model, new [] { Point(center), Point(FluidParameters.Min) }))
            {
                state.ConfigureMotion(dt, 0, center, shape, 0, false);
                state.Substep(0, false);
                var pos = Read(state.Positions);
                var expected = shape == ObstacleShape.Sphere ? center + Vector3.right * (FluidParameters.SphereRadius + model.radius)
                    : center + Vector3.forward * (FluidParameters.HalfBox.z + model.radius);
                Require(Vector3.Distance(pos[0], expected) < 2e-6f, shape + " center projection");
                Require(((Vector3)Read(state.Velocity)[0]).magnitude < 2e-5f, shape + " rest after overlap repair");
                Require(Vector3.Distance(pos[1], FluidParameters.Min + Vector3.one * model.radius) < 2e-6f, "tank corner");
            }

            foreach (ObstacleShape shape in Enum.GetValues(typeof(ObstacleShape)))
            {
                float width = (shape == ObstacleShape.Sphere ? FluidParameters.SphereRadius : FluidParameters.HalfBox.x) + model.radius;
                var left = center - Vector3.right * .5f;
                var right = center + Vector3.right * .5f;
                using (var state = new ParticleSystemGpu(model, new[] { Point(left), Point(right) }))
                {
                    state.Velocity.SetData(new[] { new Vector4(120,0,0,0), new Vector4(-120,0,0,0) });
                    state.ConfigureMotion(dt, 0, center, shape, 0, false);
                    state.Substep(0, false);
                    var pos = Read(state.Positions);
                    Require(Vector3.Distance(pos[0], center - Vector3.right * width) < 2e-6f, shape + " forward sweep");
                    Require(Vector3.Distance(pos[1], center + Vector3.right * width) < 2e-6f, shape + " reverse sweep");
                    report.sweptObstacleChecks += 2;
                }
                using (var state = new ParticleSystemGpu(model, new[] { Point(center) }))
                {
                    state.ConfigureMotion(dt, 0, right, shape, 0, false, right - left);
                    state.Substep(3, false);
                    Require(Vector3.Distance(Read(state.Positions)[0], right + Vector3.right * width) < 2e-6f,
                        shape + " translating obstacle and three stationary-pose corrections");
                    report.sweptObstacleChecks++;
                }
            }
        }

        static void RunGrid(FluidParameters model, Report report)
        {
            const int n = 269;
            var points = new Vector4[n];
            var origin = new Vector3(.01f, .49f, .01f);
            for (int i = 0; i < 259; i++) points[i] = Point(origin + Vector3.right * ((i%17) * .00001f));
            points[259] = Point(FluidParameters.Min);
            points[260] = Point(FluidParameters.Max);
            points[261] = Point(FluidParameters.Max - Vector3.one * .01f);
            points[262] = Point(new Vector3(-1, 1, 0));
            points[263] = Point(new Vector3(-1, 1, model.h)); // exactly at support
            var edge = FluidParameters.Min + Vector3.one * (3 * model.h);
            points[264] = Point(edge - Vector3.one * .0001f);
            points[265] = Point(edge + Vector3.one * .0001f);
            points[266] = Point(origin); // coincident IDs
            points[267] = Point(new Vector3(.64f, 1.24f, -.65f));
            points[268] = Point(new Vector3(.64f, 1.24f, -.65f + .5f*model.h));
            using (var state = new ParticleSystemGpu(model, points))
            {
                CheckGrid(state, points, report);
                state.Evaluate(state.Positions, model.pressure, true);
                foreach (var d in Read(state.Delta))
                    Require(float.IsFinite(d.sqrMagnitude), "coincident gradient");
                var events = ReadInts(state.Events);
                Require(events[0] == 0 && events[2] == 0, "valid grid reported error");

                points[0] = Point(new Vector3(float.NaN, .5f, 0));
                points[1] = Point(FluidParameters.Max + Vector3.one);
                state.Positions.SetData(points);
                state.Grid.Build(state.Positions);
                events = ReadInts(state.Events);
                Require(events[0] == 2 && events[2] == 0 && ReadInts(state.Grid.Offsets)[model.cells] == n,
                    "invalid grid positions must be counted and quarantined");
            }
            report.denseCaseParticles = n;
            report.maximumGridCells = Math.Max(report.maximumGridCells, model.cells);
            report.gridCases++;
        }

        static void CheckGrid(ParticleSystemGpu state, Vector4[] points, Report report)
        {
            var offsets = ReadInts(state.Grid.Offsets);
            var ids = ReadInts(state.Grid.Ids);
            Require(offsets[0] == 0 && offsets[offsets.Length-1] == points.Length, "scan sentinel");
            for (int i = 1; i < offsets.Length; i++) Require(offsets[i] >= offsets[i-1], "scan monotonicity");
            var seen = new bool[points.Length];
            foreach (uint id in ids)
            {
                Require(id < points.Length && !seen[id], "scatter permutation");
                seen[id] = true;
            }
            using (var matrix = new GraphicsBuffer(GraphicsBuffer.Target.Structured, points.Length * points.Length, 4))
            {
                matrix.SetData(new uint[matrix.count]);
                state.ReadNeighborMatrix(matrix);
                uint[] actual = ReadInts(matrix);
                float h = state.Model.h;
                for (int i = 0; i < points.Length; i++)
                for (int j = 0; j < points.Length; j++)
                {
                    bool expected = i != j && (points[i] - points[j]).sqrMagnitude < h*h;
                    if ((actual[i*points.Length+j] != 0) != expected)
                        throw new InvalidOperationException($"GPU neighbor set differs at {i},{j}.");
                }
                report.checkedNeighborPairs += matrix.count;
            }
        }

        static void RunPbf(FluidParameters model, Report report)
        {
            var file = Resources.Load<TextAsset>("FluidLab/Simulation/ReferenceFixture");
            if (file == null) throw new InvalidOperationException("Missing independent Python fixture.");
            var fixture = JsonUtility.FromJson<Fixture>(file.text);
            var points = Array.ConvertAll(fixture.positions, Point);
            using (var state = new ParticleSystemGpu(model, points))
            {
                Vector4[] on = null;
                foreach (bool enabled in new[] { true, false })
                {
                    var expected = enabled ? fixture.on : fixture.off;
                    Require(points.Length > 1 && expected.rho.Length == points.Length &&
                        expected.lambda.Length == points.Length && expected.delta.Length == points.Length, "fixture dimensions");
                    state.Evaluate(state.Positions, enabled ? model.pressure : 0, true);
                    var stats = Read(state.Diagnostics);
                    var delta = Read(state.Delta);
                    for (int i = 0; i < points.Length; i++)
                    {
                        var rhoError = Mathf.Abs(stats[i].x * FluidParameters.Density - expected.rho[i]);
                        var lambdaError = Mathf.Abs(stats[i].z - expected.lambda[i]);
                        var deltaError = Vector3.Distance(delta[i], expected.delta[i]);
                        Require(rhoError < .02f + 5e-5f*Mathf.Abs(expected.rho[i]), "fixture density at " + i);
                        Require(lambdaError < 1e-7f + 5e-5f*Mathf.Abs(expected.lambda[i]), "fixture lambda at " + i);
                        Require(deltaError < 2e-5f, "fixture delta at " + i);
                        report.maxDensityErrorKg = Mathf.Max(report.maxDensityErrorKg, rhoError);
                        report.maxLambdaErrorM2 = Mathf.Max(report.maxLambdaErrorM2, lambdaError);
                        report.maxDeltaErrorM = Mathf.Max(report.maxDeltaErrorM, deltaError);
                        if (!enabled) report.pressureDeltaDifferenceM = Mathf.Max(report.pressureDeltaDifferenceM,
                            Vector3.Distance(on[i], delta[i]));
                    }
                    if (enabled) on = delta;
                }
                Require(report.pressureDeltaDifferenceM > 4e-5f, "pressure response");
            }
        }

        static void RunCompression(FluidParameters model, Report report)
        {
            foreach (float spacing in new[] { .052f, .04f })
            {
                var points = new Vector4[125];
                int n = 0;
                for (int x = -2; x <= 2; x++)
                for (int y = -2; y <= 2; y++)
                for (int z = -2; z <= 2; z++)
                    points[n++] = Point(new Vector3(x*spacing,.5f+y*spacing,z*spacing));
                using (var state = new ParticleSystemGpu(model, points))
                {
                    state.Evaluate(state.Positions, 0, true);
                    var before = Read(state.Diagnostics);
                    var delta = Read(state.Delta);
                    for (int i = 0; i < n; i++)
                    {
                        Vector3 previous = points[i];
                        points[i] = Point(previous + (Vector3)delta[i]);
                        if (spacing == .04f && Cell(model, previous) != Cell(model, points[i])) report.crossedCellIds++;
                    }
                    state.Positions.SetData(points);
                    state.Evaluate(state.Positions, 0, true);
                    CheckGrid(state, points, report);
                    if (spacing == .052f)
                    {
                        var after = Read(state.Diagnostics);
                        for (int i = 0; i < n; i++)
                        {
                            if (i/25 == 0 || i/25 == 4 || i/5%5 == 0 || i/5%5 == 4 || i%5 == 0 || i%5 == 4) continue;
                            report.compressionBefore += Mathf.Max(before[i].x-1, 0) / 27;
                            report.compressionAfter += Mathf.Max(after[i].x-1, 0) / 27;
                        }
                        Require(report.compressionAfter < report.compressionBefore, "interior pressure-off correction direction");
                    }
                }
            }
            Require(report.crossedCellIds > 0, "cross-cell iteration fixture");
        }

        static Vector3Int Cell(FluidParameters model, Vector3 p) =>
            Vector3Int.FloorToInt((p - FluidParameters.Min) / model.h);

        static void RunStability(FluidParameters model, Report report)
        {
            // Sample at fixed ticks, including the initial impact with the floor and the open gate.
            const int count = 4096, total = 360, interval = 30;
            report.stabilityParticles = count;
            report.stabilityTicks = total;
            var compression = new float[count * (total/interval)];
            int nearFloor = 0;
            using (var state = new ParticleSystemGpu(model, model.Seed(count, LabPreset.DamBreak)))
            {
                float gate = 0;
                for (int tick = 1; tick <= total; tick++)
                {
                    for (int s = 0; s < 2; s++)
                    {
                        if (tick > 30) gate = Mathf.Min(FluidParameters.Max.y + 2*model.radius, gate + 1.5f/120);
                        state.ConfigureMotion(1f/120, -9.81f, new Vector3(.62f,.30f,0), ObstacleShape.Sphere, gate, true);
                        state.Substep(3, s == 1);
                    }
                    if (tick % interval != 0) continue;
                    var diagnostics = Read(state.Diagnostics);
                    var positions = Read(state.Positions);
                    var velocities = Read(state.Velocity);
                    int downstream = 0;
                    for (int i = 0; i < count; i++)
                    {
                        Vector3 p = positions[i];
                        float speed = velocities[i].magnitude, ratio = diagnostics[i].x;
                        Require(float.IsFinite(p.sqrMagnitude) && float.IsFinite(speed) && float.IsFinite(ratio), "long-run finite state");
                        Vector3 lo = FluidParameters.Min + Vector3.one * (model.radius - 1e-5f);
                        Vector3 hi = FluidParameters.Max - Vector3.one * (model.radius - 1e-5f);
                        Require(p.x >= lo.x && p.y >= lo.y && p.z >= lo.z && p.x <= hi.x && p.y <= hi.y && p.z <= hi.z, "long-run tank boundary");
                        if (tick <= 30) Require(p.x <= FluidParameters.GateX - FluidParameters.GateHalf - model.radius + 1e-5f, "escaped closed gate");
                        if (p.x > FluidParameters.GateX + FluidParameters.GateHalf + model.radius) downstream++;
                        if (p.y < FluidParameters.Min.y + model.h) nearFloor++;
                        report.maxSpeed = Mathf.Max(report.maxSpeed, speed);
                        float positive = Mathf.Max(0, ratio - 1);
                        compression[report.stabilitySamples++] = positive;
                        report.positiveCompressionMean += positive / compression.Length;
                    }
                    report.peakDownstreamAfterOpening = Math.Max(report.peakDownstreamAfterOpening, downstream);
                }
                uint[] events = ReadInts(state.Events);
                report.correctionClamps = events[3];
                Require(events[0] == 0 && events[1] == 0 && events[2] == 0, "long-run diagnostic counters");
            }
            Array.Sort(compression);
            report.positiveCompressionP95 = compression[(int)Math.Ceiling(.95*compression.Length)-1];
            report.nearFloorFraction = (float)nearFloor / report.stabilitySamples;
            Require(report.peakDownstreamAfterOpening > 0, "opened gate remained impermeable");
            Require(report.nearFloorFraction > 0 && report.maxSpeed < 15 && report.positiveCompressionP95 < .35f,
                "long-run pressure, speed or floor contact");
        }
    }
}
