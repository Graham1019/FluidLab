using NUnit.Framework;
using UnityEngine;

namespace FluidLab.Tests
{
    public class ComputeTests
    {
        [Test] public void TypedBufferRoundTrip()
        {
            var probe = ComputeProbe.Run();
            Assert.AreEqual(205u, probe.last);
            Assert.AreEqual(67u, probe.tailGuard);
        }
        [Test] public void NumericFixturesAndLongRun() => Assert.IsNotEmpty(SimulationValidation.Run());

        [Test] public void SwitchingFloorSphereToBoxKeepsParticleClear()
        {
            var go = new GameObject("Shape switch test");
            try
            {
                var driver = go.AddComponent<SimulationDriver>();
                driver.ResetSimulation(LabPreset.Inspect, 32768);
                driver.GravityScale = 0;
                Vector3 start = driver.ObstaclePosition;
                driver.SetObstacleTarget(new Vector3(start.x, driver.TankMin.y, start.z));
                int ticks = Mathf.CeilToInt((start - driver.ObstacleTarget).magnitude / (.5f * driver.Spacing)) + 1;
                for (int i = 0; i < ticks; i++) driver.StepOnce();
                Assert.That(driver.ObstaclePosition, Is.EqualTo(driver.ObstacleTarget));

                // Plant one isolated resting particle directly below the probe.
                var floor = new Vector4(start.x, driver.TankMin.y + driver.Radius, start.z, 1);
                driver.Positions.SetData(new[] { floor }, 0, 0, 1);
                driver.Velocities.SetData(new[] { Vector4.zero }, 0, 0, 1);
                driver.SetObstacleShape(ObstacleShape.Box);
                float expectedCenter = driver.TankMin.y + driver.ObstacleHalfSize.y + 2 * driver.Radius + .001f;
                const float tolerance = 2e-6f;
                Assert.That(driver.ObstaclePosition.y, Is.EqualTo(expectedCenter).Within(tolerance),
                    "A paused shape switch must immediately leave room for the floor particle");
                driver.StepOnce();
                var particle = new Vector4[1];
                driver.Positions.GetData(particle, 0, 0, 1);
                Assert.That(Vector4.Distance(particle[0], floor), Is.LessThan(tolerance));
                float clearance = driver.ObstaclePosition.y - driver.ObstacleHalfSize.y - driver.Radius - particle[0].y;
                Assert.That(clearance, Is.EqualTo(.001f).Within(tolerance));

                // Switching a legal center must preserve a pending drag and its speed limit.
                Vector3 before = driver.ObstaclePosition;
                driver.SetObstacleTarget(before + Vector3.left * .3f);
                Vector3 target = driver.ObstacleTarget;
                driver.SetObstacleShape(ObstacleShape.Sphere);
                Assert.That(driver.ObstaclePosition, Is.EqualTo(before));
                Assert.That(driver.ObstacleTarget, Is.EqualTo(target));
                driver.StepOnce();
                Assert.That(Vector3.Distance(driver.ObstaclePosition, before),
                    Is.EqualTo(.5f * driver.Spacing).Within(tolerance));
            }
            finally { Object.DestroyImmediate(go); }
        }
    }
}
