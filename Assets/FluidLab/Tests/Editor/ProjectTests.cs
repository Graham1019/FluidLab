using System.Linq;
using System;
using System.IO;
using System.Security.Cryptography;
using FluidLab.Editor;
using NUnit.Framework;
using UnityEditor;
using UnityEditor.Rendering;
using UnityEditor.SceneManagement;
using UnityEngine;

namespace FluidLab.Tests
{
    public class ProjectTests
    {
        [Test] public void PipelineAssetsAndShadersResolve() => LabProject.CheckSetup();

        [Test] public void WaterNormalsStagesCompile()
        {
            var shader = Resources.Load<Shader>("FluidLab/Rendering/Surface");
            var subshader = ShaderUtil.GetShaderData(shader).GetSubshader(0);
            var pass = Enumerable.Range(0, subshader.PassCount).Select(subshader.GetPass)
                .Single(p => p.Name == "Normals");
            var target = EditorUserBuildSettings.activeBuildTarget;
            var platform = target == BuildTarget.StandaloneOSX ? ShaderCompilerPlatform.Metal : ShaderCompilerPlatform.D3D;
            foreach (var stage in new[] { ShaderType.Vertex, ShaderType.Fragment })
            {
                var result = pass.CompileVariant(stage, Array.Empty<string>(), platform, target);
                var diagnostics = string.Join("\n", result.Messages.Select(m => m.message));
                Assert.IsTrue(result.Success, diagnostics);
                Assert.IsNotEmpty(result.ShaderData);
                StringAssert.DoesNotContain("uninitialized variable (Difference)", diagnostics);
                using var hash = SHA256.Create();
                Debug.Log($"Water Normals {platform} {stage} {result.ShaderData.Length} bytes SHA-256 " +
                    BitConverter.ToString(hash.ComputeHash(result.ShaderData)).Replace("-", "").ToLowerInvariant());
            }
        }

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
