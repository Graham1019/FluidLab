using NUnit.Framework;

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
    }
}
