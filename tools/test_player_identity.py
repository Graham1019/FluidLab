"""Fixture-only launcher checks. These tests do not start an Editor or a Player."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

import package_player as package
import run
import benchmark


class PlayerIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="FluidLab 中文 路径 ")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name).resolve()
        self.player = self.folder / "Player" / "FluidLab.exe"
        self.player.parent.mkdir()
        # A PE/COFF header is sufficient for the binary-layout verifier.
        data = bytearray(128)
        data[:2] = b"MZ"
        struct.pack_into("<I", data, 0x3c, 64)
        data[64:70] = b"PE\0\0\x64\x86"
        self.player.write_bytes(data)
        (self.player.parent / "UnityPlayer.dll").write_bytes(b"fixture")
        self.assets = self.player.parent / "FluidLab_Data/StreamingAssets"
        self.assets.mkdir(parents=True)
        (self.assets.parent / "globalgamemanagers").write_bytes(b"fixture")
        self.target = "StandaloneWindows64"
        self.sha = package.resolve_commit("HEAD")
        self.stamp = package.expected_build(self.target, self.sha)
        self.inner = self.assets / "build-info.json"
        self.outer = self.folder / "build-info.json"
        self.out = self.folder / "evidence"
        self.write_build()

    def write_build(self, **changes):
        stamp = dict(self.stamp, **changes)
        package.write_json(self.outer, stamp)
        package.write_json(self.inner, stamp)
        package.write_json(self.folder / "build-content.json",
                           {"build": stamp, "files": package.inventory(self.player.parent, self.target)})

    def verify(self):
        return package.verify_player(self.player, self.target, self.sha)

    def invoke(self, job, child, extra=()):
        argv = ["run.py", job, "--target", self.target, "--player", str(self.player),
                "--out", str(self.out), *extra]
        with patch.object(sys, "argv", argv), patch.object(run, "LOCK", self.folder / "lease"), \
                patch.object(run, "run_child", side_effect=child):
            run.main()

    def test_old_candidate_rejected_before_launch(self):
        old = "bf418fd1ed66ed04f8e2ef5eec398922b33bacec"
        stamp = {"sha":old, "inputDigest":"1"*64, "target":self.target, "configuration":"Release"}
        package.write_json(self.assets / "build-info.json", stamp)
        package.write_json(self.folder / "build-info.json", stamp)
        out = self.folder / "evidence"

        def simulated_child(*args, **kwargs):
            package.write_json(out / "complete.json", dict(stamp, environment="Player", api="Direct3D11"))
            return 0

        argv = ["run.py", "validate", "--target", self.target, "--player", str(self.player), "--out", str(out)]
        with patch.object(sys, "argv", argv), patch.object(run, "LOCK", self.folder / "lease"), \
                patch.object(run, "run_child", side_effect=simulated_child) as child:
            with self.assertRaisesRegex(ValueError, "sha"):
                run.main()
            child.assert_not_called()

    def test_explicit_sha_is_enforced(self):
        self.write_build(sha="0"*40)
        with self.assertRaisesRegex(ValueError, "sha"):
            self.invoke("bench", lambda *a, **k: self.fail("stale binary launched"), ["--expected-sha", self.sha])

    def test_validate_rejects_unexecuted_tiers_before_launch(self):
        for count in (16384, 32768):
            with self.subTest(count=count), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.invoke("validate", lambda *a, **k: self.fail("wrong tier was launched"), ["--count", str(count)])
            self.assertFalse((self.out / "run-request.json").exists())

    def test_digest_target_and_configuration(self):
        for field, value in (("inputDigest", "0"*64), ("target", "StandaloneOSX"), ("configuration", "Development")):
            with self.subTest(field=field):
                self.write_build(**{field:value})
                with self.assertRaisesRegex(ValueError, field):
                    self.verify()

    def test_missing_metadata_and_embedded_receipt_conflict(self):
        for path in (self.inner, self.outer, self.folder/"build-content.json"):
            with self.subTest(missing=path.name):
                self.write_build()
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    self.verify()
        self.write_build()
        package.write_json(self.inner, dict(self.stamp, inputDigest="0"*64))
        with self.assertRaisesRegex(ValueError, "Embedded"):
            self.verify()

    def test_modified_payload(self):
        self.player.write_bytes(self.player.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "inventory"):
            self.verify()

    def test_relocated_child_uses_external_working_directory(self):
        report = self.folder / "cwd.txt"
        probe = [sys.executable, "-c",
                 "import pathlib,sys;pathlib.Path(sys.argv[1]).write_text(str(pathlib.Path.cwd()),encoding='utf-8')",
                 report]
        launch = run.run_child

        def child(argv, timeout, env, handle, cwd):
            # Exercise the real subprocess launcher with the cwd chosen by run.main.
            self.assertEqual(argv[0], self.player)
            self.assertNotIn("-Screenmanager Is Retina Ready", argv)
            self.assertEqual(launch(probe, timeout, env, handle, cwd=cwd), 0)
            return 1

        with self.assertRaisesRegex(SystemExit, "exit 1"):
            self.invoke("validate", child)
        self.assertEqual(Path(report.read_text(encoding="utf-8")), self.player.parent)
        self.assertFalse(self.player.parent.is_relative_to(run.ROOT))
        self.assertEqual(json.loads((self.out/"run-request.json").read_text())["cwd"], str(self.player.parent))

    def test_macos_retina_override_is_scoped_to_validation_on_timeout(self):
        for job in ("validate", "bench"):
            self.out = self.folder / job
            def child(argv, timeout, env, handle, cwd):
                self.assertNotIn("-screen-retina-ready", argv)
                if job == "validate":
                    option = argv.index("-Screenmanager Is Retina Ready")
                    self.assertEqual(argv[option+1], "<integer>0</integer>")
                else:
                    self.assertNotIn("-Screenmanager Is Retina Ready", argv)
                raise subprocess.TimeoutExpired(argv, 1)

            with self.subTest(job=job), patch.object(package, "verify_player", return_value=self.verify()), \
                    self.assertRaises(subprocess.TimeoutExpired):
                self.invoke(job, child, ["--target","StandaloneOSX"])
            result = json.loads((self.out/"process-result.json").read_text())
            request = json.loads((self.out/"run-request.json").read_text())
            self.assertEqual(result["error"], "TimeoutExpired")
            self.assertEqual(request.get("screenRetinaReady"), False if job == "validate" else None)

    @unittest.skipUnless(sys.platform == "darwin", "Uses Apple's NSUserDefaults")
    def test_native_retina_argument_overrides_absent_zero_and_one_without_saving(self):
        # Use Foundation with a process-local fallback to exercise the same numeric lookup
        # as Unity's native Player. The probe never opens a window or writes preferences.
        probe = self.folder/"read-preference"
        source = self.folder/"read-preference.m"
        source.write_text('''
#import <Foundation/Foundation.h>
int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSString *key = @"Screenmanager Is Retina Ready";
        NSUserDefaults *prefs = NSUserDefaults.standardUserDefaults;
        NSString *seed = [NSString stringWithUTF8String:argv[1]];
        if (![seed isEqualToString:@"absent"])
            [prefs registerDefaults:@{key: @(seed.intValue)}];
        id value = [prefs valueForKey:key];
        if (value && ![value isKindOfClass:NSNumber.class]) return 1;
        id original = [prefs volatileDomainForName:NSRegistrationDomain][key];
        printf("%s %s", original ? [[original description] UTF8String] : "absent",
               value ? [[value description] UTF8String] : "absent");
    }
    return 0;
}
''', encoding="utf-8")
        subprocess.run(["xcrun","clang","-fobjc-arc","-framework","Foundation",source,"-o",probe],check=True)

        def child(argv, timeout, env, handle, cwd):
            for prior in ("absent", "0", "1"):
                for options, expected in (([], prior), (argv[1:], "0"), ([], prior)):
                    observed = subprocess.check_output([probe, prior, *options], text=True)
                    self.assertEqual(observed, prior + " " + expected)
            return 1

        with patch.object(package, "verify_player", return_value=self.verify()), self.assertRaisesRegex(SystemExit, "exit 1"):
            self.invoke("validate", child, ["--target","StandaloneOSX"])

    def test_existing_evidence_is_never_reused(self):
        self.out.mkdir()
        (self.out / "unity.log").write_text("old")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.invoke("validate", lambda *a, **k: self.fail("old evidence reused"))

    def create_bench_evidence(self, previous=False):
        self.out.mkdir(exist_ok=True)
        request = {"runId": "current", "job": "bench", "build": self.stamp,
                   "particles": 4096, "payloadSha256": self.verify()[2]}
        completion = dict(self.stamp, runId="previous" if previous else "current", environment="Player",
                          api="Direct3D11", device="fixture")
        package.write_json(self.out/"complete.json", completion)
        (self.out/"unity.log").write_text("FluidLab invocation current", encoding="utf-8")
        for number in range(1, 4):
            package.write_json(self.out/f"round-{number}.json", {
                "runId":"current", "build":self.stamp, "round":number, "particles":4096,
                "development":False, "api":"Direct3D11"})
        return request

    def test_stale_completion_or_log(self):
        request = self.create_bench_evidence(previous=True)
        with self.assertRaisesRegex(ValueError, "Completion"):
            run.check_evidence(self.out, "bench", request)
        request = self.create_bench_evidence()
        (self.out/"unity.log").write_text("FluidLab invocation previous", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "log"):
            run.check_evidence(self.out, "bench", request)

    def test_round_from_other_build_and_same_build_previous_run(self):
        path = self.out/"round-2.json"
        for changed in ({"build":dict(self.stamp, inputDigest="0"*64)}, {"runId":"previous"}):
            with self.subTest(change=changed):
                request = self.create_bench_evidence()
                raw = json.loads(path.read_text())
                raw.update(changed)
                package.write_json(path, raw)
                with self.assertRaisesRegex(ValueError, "Benchmark round"):
                    run.check_evidence(self.out, "bench", request)

    def test_screenshot_fingerprints_bound_to_completion(self):
        request = self.create_bench_evidence()
        request["source"] = request.pop("build")
        completion = json.loads((self.out/"complete.json").read_text())
        completion.update(environment="Editor", api="Metal", captures=[])
        names = ["DamBreak-Water", "Stir-Water", *("Inspect-" + v for v in run.VIEWS)]
        for name in names:
            path = self.out / (name + ".png")
            path.write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 10, 10) + b"fixture")
            completion["captures"].append({"name":path.name, "sha256":package.digest(path)})
        package.write_json(self.out/"complete.json", completion)
        for name in ["compute.json", "simulation.json", "surface.txt"]:
            (self.out / name).write_text("fixture")
        run.check_evidence(self.out, "editor-images", request)
        path.write_bytes(path.read_bytes() + b"other image")
        with self.assertRaisesRegex(ValueError, "Screenshots differ"):
            run.check_evidence(self.out, "editor-images", request)

    def test_real_window_resize_requires_water_and_both_sizes(self):
        request = self.create_bench_evidence()
        package.write_json(self.out/"simulation.json", {"stabilityParticles":4096})
        state = {"view":"Water", "tick":1, "beforeWidth":1280, "beforeHeight":720,
                 "afterWidth":961, "afterHeight":573}
        for problem in ({"view":"Particles"}, {"afterWidth":1280}, {"tick":-1}):
            with self.subTest(problem=problem), self.assertRaisesRegex(ValueError,"paused Water"):
                package.write_json(self.out/"resize-water.json", dict(state, **problem))
                run.check_evidence(self.out,"validate",request)

    def test_validation_receipt_requires_measured_4k(self):
        request = self.create_bench_evidence()
        for requested, observed in ((32768, 4096), (4096, 32768), (4096, None)):
            with self.subTest(requested=requested, observed=observed):
                request["particles"] = requested
                package.write_json(self.out/"simulation.json", {"stabilityParticles":observed})
                with self.assertRaisesRegex(ValueError, "4096"):
                    run.check_evidence(self.out, "validate", request)

    def test_benchmark_reducer_rejects_replaced_raw_data_or_payload(self):
        request = self.create_bench_evidence()
        hashes = run.check_evidence(self.out, "bench", request)
        package.write_json(self.out/"evidence-receipt.json", {"request":request, "filesSha256":hashes})
        with self.assertRaisesRegex(ValueError, "receipt"):
            benchmark.summarize(self.out, 4096, 360, 900, self.stamp, "0"*64)
        (self.out/"round-1.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "validated runtime evidence"):
            benchmark.summarize(self.out, 4096, 360, 900, self.stamp, request["payloadSha256"])


class FrozenLauncherTests(unittest.TestCase):
    """Run the admission and audit paths against a disposable Git project."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Frozen FluidLab ")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.project = self.folder/"project"
        self.asset = self.project/"Assets/scene.unity"
        self.asset.parent.mkdir(parents=True)
        self.asset.write_text("frozen")
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        subprocess.run(["git", "add", "Assets"], cwd=self.project, check=True)
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
                        "-c", "commit.gpgsign=false", "commit", "-qm", "frozen"], cwd=self.project, check=True)
        for module, key, value in ((run, "ROOT", self.project), (package, "ROOT", self.project),
                                   (run, "OUT", self.folder/"artifacts"), (run, "LOCK", self.folder/"lease")):
            patcher = patch.object(module, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def job(self, name, worker, output=None):
        output = output or self.folder/name
        args = ["run.py", name, "--editor", sys.executable, "--out", str(output)]
        with patch.object(sys,"argv",args), patch.object(run,"run_child",side_effect=worker):
            run.main()
        return output

    def test_import_uses_plain_editor_and_preserves_frozen_inputs(self):
        def editor(argv, timeout, env, handle, cwd):
            self.assertIn("-batchmode", argv)
            self.assertIn("-quit", argv)
            self.assertNotIn("-executeMethod", argv)
            self.assertNotIn("FLUIDLAB_SHA", env)
            self.assertEqual(cwd, self.project)
            return 0

        output = self.job("import", editor)
        before = json.loads((output/"inputs-before.json").read_text())
        self.assertEqual(before["status"], [])
        self.assertEqual(before, json.loads((output/"inputs-after.json").read_text()))
        self.assertEqual(json.loads((output/"process-result.json").read_text())["exitCode"], 0)

    def test_dirty_input_rejected_before_frozen_job(self):
        self.asset.write_text("preexisting change")
        for job in ("import", "edit-tests", "play-tests", "build"):
            with self.subTest(job=job), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.job(job, lambda *a, **k: self.fail("dirty editor launched"))
            output = self.folder/job
            self.assertTrue(json.loads((output/"inputs-before.json").read_text())["status"])
            self.assertFalse((output/"process-result.json").exists())

    def assert_frozen_refuses(self, job, *paths):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.job(job, lambda *a, **k: self.fail("mismatched bytes launched"))
        snapshot = json.loads((self.folder/job/"inputs-before.json").read_text())
        self.assertEqual(snapshot["status"], [])
        self.assertTrue(set(paths) <= set(snapshot["mismatchedPaths"]))
        self.assertFalse((self.folder/job/"run-request.json").exists())

    def test_hidden_index_changes_refused_by_all_frozen_jobs(self):
        for flag in ("--assume-unchanged", "--skip-worktree"):
            subprocess.run(["git", "update-index", flag, "Assets/scene.unity"], cwd=self.project, check=True)
            self.asset.write_text("hidden content")
            for job in ("import", "edit-tests", "play-tests", "editor-images", "build"):
                with self.subTest(flag=flag, job=job):
                    self.assert_frozen_refuses(job, "Assets/scene.unity")
                    (self.folder/job/"inputs-before.json").unlink()
            self.asset.write_text("frozen")
            subprocess.run(["git", "update-index", flag.replace("--","--no-",1), "Assets/scene.unity"],
                           cwd=self.project, check=True)

    def test_ignored_untracked_asset_checked_and_local_package_policy_excluded(self):
        (self.project/"ProjectSettings").mkdir()
        policy = self.project/"ProjectSettings/PackageManager.policy"
        extra = self.project/"Assets/ignored.asset"
        (self.project/".git/info/exclude").write_text("ProjectSettings/PackageManager.policy\nAssets/ignored.asset\n")
        policy.write_text("local-editor-policy")
        self.job("import", lambda *a, **k: 0, self.folder/"clean")
        extra.write_text("uncommitted asset")
        self.assert_frozen_refuses("build", "Assets/ignored.asset")

    def test_raw_eol_change_rejected_on_a_pinned_lf_input(self):
        self.asset.write_bytes(b"line\n")
        (self.project/".gitattributes").write_bytes(b"*.unity text eol=lf\n")
        subprocess.run(["git", "add", ".gitattributes", "Assets"], cwd=self.project, check=True)
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@localhost",
                        "-c", "commit.gpgsign=false", "commit", "-qm", "pinned LF"], cwd=self.project, check=True)
        subprocess.run(["git", "update-index", "--assume-unchanged", "Assets/scene.unity"],
                       cwd=self.project, check=True)
        self.asset.write_bytes(b"line\r\n")
        self.assertEqual(package.git("rev-parse", "HEAD:Assets/scene.unity"),
                         package.git("hash-object", "--path=Assets/scene.unity", "Assets/scene.unity"))
        self.assert_frozen_refuses("editor-images", "Assets/scene.unity")

    @unittest.skipIf(os.name == "nt", "Windows does not preserve Git's executable bit")
    def test_ignored_executable_bit_and_symlink_replacement(self):
        subprocess.run(["git", "config", "core.fileMode", "false"], cwd=self.project, check=True)
        self.asset.chmod(self.asset.stat().st_mode | 0o100)
        self.assert_frozen_refuses("build", "Assets/scene.unity")
        subprocess.run(["git", "update-index", "--assume-unchanged", "Assets/scene.unity"],
                       cwd=self.project, check=True)
        other = self.folder/"same-bytes"
        other.write_text("frozen")
        self.asset.unlink()
        self.asset.symlink_to(other)
        self.assert_frozen_refuses("import", "Assets/scene.unity")

    def test_import_and_failed_build_retain_input_drift_and_real_exit(self):
        for job, code in (("import", 0), ("build", 198)):
            with self.subTest(job=job):
                self.asset.write_text("frozen")
                output = self.folder/job

                def editor(argv, timeout, env, handle, cwd):
                    self.asset.write_text("serialized")
                    (output/"unity.log").write_text("fixture Editor log")
                    return code

                with self.assertRaisesRegex(SystemExit, f"Unity exit {code}.*Frozen project inputs changed"):
                    self.job(job, editor, output)
                before = json.loads((output/"inputs-before.json").read_text())
                after = json.loads((output/"inputs-after.json").read_text())
                self.assertEqual(before["inputDigest"], after["inputDigest"])
                self.assertNotEqual(before["workingInputDigest"], after["workingInputDigest"])
                self.assertNotEqual(before["status"], after["status"])
                self.assertEqual(json.loads((output/"process-result.json").read_text())["exitCode"], code)
                self.assertEqual((output/"unity.log").read_text(), "fixture Editor log")
                self.assertEqual(self.asset.read_text(), "serialized")
                self.assertFalse((output/"build-content.json").exists())


if __name__ == "__main__":
    unittest.main()
