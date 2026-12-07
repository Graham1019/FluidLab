"""Negative checks against an isolated Git tree with a real generating commit."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import check_evidence as evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        patcher = patch.object(evidence,"ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.git("init","-q")
        self.source = self.root / "kernel.cs"
        self.source.write_bytes(b"original\n")
        self.git("add",".")
        self.git("-c","user.name=test","-c","user.email=test@example.invalid","commit","-qm","source")
        self.commit = self.git("rev-parse","HEAD").strip()
        self.report = self.root / "required.json"
        self.valid = dict(scope="unit fixture", source_commit=self.commit,
                          source_sha256={"kernel.cs":hashlib.sha256(self.source.read_bytes()).hexdigest()})

    def git(self,*args):
        return subprocess.check_output(["git",*args],cwd=self.root,text=True)

    def verify(self):
        evidence.fingerprints(self.report, {"kernel.cs"})

    def write(self, report):
        self.report.write_text(json.dumps(report))

    def test_required_file_and_complete_scope(self):
        with self.assertRaises(FileNotFoundError):
            self.verify()
        self.write(self.valid)
        self.verify()
        for missing in self.valid:
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                self.write({k:v for k,v in self.valid.items() if k != missing})
                self.verify()
        for table in ({}, [], {"other":"0"*64}, {"kernel.cs":"f99"}, {"kernel.cs":"0"*64}):
            with self.subTest(table=table), self.assertRaises(ValueError):
                self.write(dict(self.valid,source_sha256=table))
                self.verify()

    def test_missing_dirty_and_staged_sources(self):
        self.write(self.valid)
        self.source.unlink()
        with self.assertRaises((ValueError,subprocess.CalledProcessError)):
            self.verify()
        self.source.write_bytes(b"dirty\n")
        with self.assertRaises(subprocess.CalledProcessError):
            self.verify()
        self.git("add","kernel.cs")
        with self.assertRaises(subprocess.CalledProcessError):
            self.verify()

    def test_staged_change_hidden_by_restored_worktree(self):
        self.write(self.valid)
        self.source.write_text("staged mutation")
        self.git("add","kernel.cs")
        self.source.write_bytes(b"original\n")
        with self.assertRaises(subprocess.CalledProcessError):
            self.verify()

    def test_invalid_generation_commit(self):
        self.write(dict(self.valid,source_commit="HEAD"))
        with self.assertRaises(ValueError):
            self.verify()

class ResultContracts(unittest.TestCase):
    def archive(self, name):
        return json.loads((evidence.EVIDENCE / (name + ".json")).read_text())

    def test_compiler_and_readback_omissions(self):
        for name, field in (("managed","scopes"), ("managed-raster","passes"),
                            ("reference-mac","results"), ("native-metal-compute","results")):
            original = self.archive(name)
            incomplete = dict(original, test_cases=21)
            del incomplete[field]
            with self.subTest(name=name), self.assertRaises((ValueError,KeyError)):
                evidence.result_contract(name, incomplete, original)

    def test_empty_target_and_missing_raster_branch(self):
        managed = self.archive("managed")
        wrong = copy.deepcopy(managed)
        wrong["scopes"]["windows-player-api"] = []
        with self.assertRaises(ValueError):
            evidence.result_contract("managed", wrong, managed)
        raster = self.archive("managed-raster")
        wrong = dict(raster, passes=[p for p in raster["passes"] if p["api_branch"] == "METAL"])
        with self.assertRaises(ValueError):
            evidence.result_contract("managed-raster", wrong, raster)

    def test_invalid_compiler_exit_and_compute_error(self):
        managed = self.archive("managed")
        wrong = copy.deepcopy(managed)
        wrong["scopes"]["macos-player-api"][0]["compiler_exit"] = 1
        with self.assertRaises(ValueError):
            evidence.result_contract("managed", wrong, managed)
        compute = self.archive("native-metal-compute")
        wrong = copy.deepcopy(compute)
        wrong["results"]["pbf"]["max_abs_error"]["rho"] = 999.
        with self.assertRaises(ValueError):
            evidence.result_contract("native-metal-compute", wrong, compute)

    def test_incomplete_or_relabelled_ccd_readbacks(self):
        baseline = self.archive("f61/native-metal-before-ccd")
        self.assertIn("sphere-high-speed", evidence.ccd_failures(baseline))
        wrong = dict(baseline, assertion_failures=[], validation_exit=0)
        with self.assertRaises(ValueError):
            evidence.ccd_failures(wrong)
        wrong = copy.deepcopy(baseline)
        del wrong["cases"]["box-reverse"]
        with self.assertRaises(ValueError):
            evidence.ccd_failures(wrong)

    def test_metal_host_and_dispatched_kernels_are_required(self):
        for change in ("host", "empty", "missing", "malformed", "extra"):
            report = self.archive("f61/native-metal-ccd")
            device = report["device"]
            table = device["msl_sha256"]
            if change == "host":
                del device["host_sha256"]
            elif change == "empty":
                table.clear()
            elif change == "missing":
                del table["Predict"]
            elif change == "malformed":
                table["Predict"] = "?"
            else:
                table["unexecuted"] = table["Predict"]
            with self.subTest(change=change), self.assertRaises(ValueError):
                evidence.completed_device(report, evidence.MOTION_KERNELS)
