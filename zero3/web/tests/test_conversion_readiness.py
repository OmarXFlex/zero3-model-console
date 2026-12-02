"""Regression coverage for the conversion status exposed by the management service."""

import os
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from zero3.web.api import create_app
from zero3.web.board import verify
from zero3.web.config import Settings
from zero3.web.conversion import container, environment, launcher


class BoardInferenceCheckTest(unittest.TestCase):
    def test_board_check_requires_all_output_values_to_match(self):
        with TemporaryDirectory() as tmp, patch("zero3.web.edge_runtime.open_session") as open_npu:
            folder = Path(tmp)
            sample = np.arange(16, dtype=np.float32).reshape(1, 1, 4, 4)
            np.savez(folder / "sample.npz", x=sample)
            session = open_npu.return_value
            session.run.return_value = {"y": sample * 0.5 - 1}
            with patch.object(verify, "print", create=True):
                verify.exercise_npu(folder)
            path, backend, ports = open_npu.call_args.args
            self.assertEqual((path, backend), (folder / "check.rknn", "npu"))
            self.assertEqual(ports["inputs"][0]["layout"], "nchw")
            np.testing.assert_array_equal(session.run.call_args.args[0]["x"], sample)
            session.run.return_value["y"][0, 0, 0, 0] = 99
            with self.assertRaises(AssertionError):
                verify.exercise_npu(folder)
            self.assertEqual(session.close.call_count, 2)


class ConversionReadinessTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch.object(environment, "_environment_cache", None).start()
        self.cli = patch.object(environment.shutil, "which", return_value="docker").start()
        self.run = patch.object(environment.subprocess, "run").start()
        patch.dict(
            os.environ,
            {"ZERO_WEB_ONNX_IMAGE": "workers/onnx:1", "ZERO_WEB_RKNN_IMAGE": "workers/rknn:1"},
        ).start()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        app = create_app(Settings(root / "state", root))
        self.addCleanup(app.extensions["zero_tasks"].pool.shutdown)
        self.client = app.test_client()

    def environment(self):
        response = self.client.get("/api/conversions/environment")
        self.assertEqual(response.status_code, 200)
        return response.json

    @staticmethod
    def docker(output="", error=""):
        return subprocess.CompletedProcess([], 1 if error else 0, output, error)

    def test_cli_missing(self):
        self.cli.return_value = None
        state = self.environment()
        self.assertFalse(state["docker_cli"])
        self.assertFalse(state["docker_daemon"])
        self.assertEqual(state["images"]["rknn"], "workers/rknn:1")
        for status in state["stages"].values():
            self.assertEqual(status["code"], "cli_missing")
            self.assertFalse(status["ready"])
            self.assertTrue(status["reason"])
        self.run.assert_not_called()

    def test_engine_failure_and_timeout(self):
        for result, code in (
            (self.docker(error="Cannot connect to the Docker daemon"), "daemon_unreachable"),
            (self.docker(error="permission denied connecting to docker.sock"), "permission_denied"),
            (subprocess.TimeoutExpired("docker", 3), "timeout"),
        ):
            with self.subTest(code=code), patch.object(environment, "_environment_cache", None):
                self.run.side_effect = [result]
                state = self.environment()
                self.assertTrue(state["docker_cli"])
                self.assertFalse(state["docker_daemon"])
                self.assertEqual(state["stages"]["onnx"]["code"], code)
                self.assertFalse(state["stages"]["rknn"]["ready"])

    def test_absent_or_wrong_platform_image_does_not_disable_other_stage(self):
        for image, code in (
            (self.docker(error="Error: No such image: workers/rknn:1"), "image_missing"),
            (self.docker("linux/amd64"), "image_incompatible"),
            (self.docker(error="plugin failed"), "image_error"),
        ):
            with self.subTest(code=code), patch.object(environment, "_environment_cache", None):
                self.run.side_effect = [
                    self.docker("linux/arm64"),
                    self.docker("linux/arm64"),
                    image,
                ]
                state = self.environment()
                self.assertTrue(state["docker_daemon"])
                self.assertTrue(state["stages"]["onnx"]["ready"])
                self.assertEqual(state["stages"]["rknn"]["code"], code)
                self.assertFalse(state["stages"]["rknn"]["ready"])

    def test_non_linux_engine(self):
        self.run.side_effect = [self.docker("windows/amd64")]
        state = self.environment()
        self.assertTrue(state["docker_daemon"])
        self.assertEqual(state["stages"]["rknn"]["code"], "unsupported_engine")

    def test_default_install_uses_one_native_image_for_both_stages_and_checks_a_real_pipeline(self):
        self.run.return_value = self.docker("linux/arm64")
        with patch.dict(os.environ, {"ZERO_WEB_ONNX_IMAGE": "", "ZERO_WEB_RKNN_IMAGE": "",
                                     "ZERO_WEB_CONVERTER_IMAGE": ""}), patch.object(container, "_invoke") as invoke:
            state = self.environment()
            self.assertEqual(set(state["images"].values()), {environment.DEFAULT_IMAGE})
            self.assertEqual(self.run.call_count, 2)  # engine plus one unique image
            verify.exercise_workers()
            command = invoke.call_args.args[0]
            self.assertEqual(invoke.call_count, 1)
            self.assertEqual(command[-1], "/opt/check_image.py")
            self.assertIn(environment.DEFAULT_IMAGE, command)
            self.assertIn("none", command)

    def test_shared_image_override_and_explicit_stage_precedence(self):
        with patch.dict(os.environ, {"ZERO_WEB_CONVERTER_IMAGE": "site/converter:3",
                                     "ZERO_WEB_ONNX_IMAGE": "", "ZERO_WEB_RKNN_IMAGE": "site/sdk:7"}):
            self.assertEqual(environment.image_name("onnx"), "site/converter:3")
            self.assertEqual(environment.image_name("rknn"), "site/sdk:7")

    def test_concurrent_ready_checks_share_snapshot_until_expiry(self):
        self.run.return_value = self.docker("linux/arm64")
        with patch.object(environment.time, "monotonic", return_value=10) as clock:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(lambda _: launcher.converter_environment(), range(16)))
            self.assertTrue(all(state["stages"]["rknn"]["ready"] for state in results))
            self.assertEqual(self.run.call_count, 3)
            self.assertTrue(all("run" not in call.args[0] for call in self.run.call_args_list))
            clock.return_value += environment._ENVIRONMENT_TTL + 1
            self.assertTrue(self.environment()["stages"]["onnx"]["ready"])
            self.assertEqual(self.run.call_count, 6)

    def test_installer_requires_workers_only_in_full_mode(self):
        device = {"online": True, "backends": ["cpu", "npu"]}
        incomplete = {
            "stages": {"onnx": {"ready": True}, "rknn": {"ready": False, "reason": "缺少镜像"}}
        }
        with patch.object(verify, "service_state", side_effect=[device, device, incomplete]) as get:
            verify.exercise_http()
            with self.assertRaisesRegex(RuntimeError, "RKNN.*缺少镜像"):
                verify.exercise_http(require_images=True)
        self.assertEqual(
            [call.args[0] for call in get.call_args_list],
            ["/api/device", "/api/device", "/api/conversions/environment"],
        )

    def test_installer_starts_each_verified_worker_using_production_isolation(self):
        self.run.return_value = self.docker("linux/amd64")
        with patch.object(container, "_invoke") as invoke:
            verify.exercise_workers()
        self.assertEqual(invoke.call_count, 2)
        for index, stage in enumerate(("onnx", "rknn")):
            args = invoke.call_args_list[index].args[0]
            self.assertIn(f"workers/{stage}:1", args)
            self.assertEqual(args[args.index("--user") + 1], "65534:65534")
            self.assertEqual(args[args.index("--network") + 1], "none")
            self.assertIn("--read-only", args)
            self.assertIn("/opt/worker.py", args[-1])
