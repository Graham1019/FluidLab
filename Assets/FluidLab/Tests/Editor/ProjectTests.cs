using System.Linq;
using System;
using System.IO;
using System.Security.Cryptography;
using FluidLab.Editor;
using NUnit.Framework;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace FluidLab.Tests
{
    public class ProjectTests
    {
        [Test] public void PipelineAssetsAndShadersResolve() => LabProject.CheckSetup();

        static string[] FrozenInputs()
        {
            using var hash = SHA256.Create();
            return new[]{"Assets","Packages","ProjectSettings"}
                .SelectMany(dir => Directory.EnumerateFiles(dir,"*",SearchOption.AllDirectories))
                .OrderBy(path => path,StringComparer.Ordinal)
                .Select(path => path + " " + Convert.ToBase64String(hash.ComputeHash(File.ReadAllBytes(path))))
                .ToArray();
        }

        [Test] public void InitializePreservesFrozenInputs()
        {
            var scene = UnityEngine.SceneManagement.SceneManager.GetActiveScene();
            var expected = FrozenInputs();
            for (int pass=0; pass<2; pass++)
            {
                LabProject.Initialize();
                CollectionAssert.AreEqual(expected,FrozenInputs(),"Frozen inputs changed during initialization");
                Assert.AreEqual(scene.handle,UnityEngine.SceneManagement.SceneManager.GetActiveScene().handle);
            }
        }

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
