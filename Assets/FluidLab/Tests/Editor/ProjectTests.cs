using System.Linq;
using FluidLab.Editor;
using NUnit.Framework;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace FluidLab.Tests
{
    public class ProjectTests
    {
        [Test] public void PipelineAssetsAndShadersResolve() => LabProject.CheckSetup();

        [Test] public void SavedLabOwnsExactlyOneSimulationAndGameCamera()
        {
            var scene = EditorSceneManager.OpenScene(LabProject.ScenePath);
            var roots = scene.GetRootGameObjects();
            Assert.AreEqual(1,roots.SelectMany(o=>o.GetComponentsInChildren<SimulationDriver>()).Count());
            Assert.AreEqual(1,roots.SelectMany(o=>o.GetComponentsInChildren<Camera>()).Count());
            var controller = roots.SelectMany(o=>o.GetComponentsInChildren<LabController>()).Single();
            Assert.IsNotNull(controller.GetComponent<LabVerification>());
            Assert.IsFalse(Camera.main.orthographic);
        }
    }
}
