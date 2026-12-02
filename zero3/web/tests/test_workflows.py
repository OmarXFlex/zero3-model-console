"""Integration regressions across storage, HTTP, raw inference and board transport."""

import io
import json
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from onnx import TensorProto, helper
from werkzeug.serving import make_server

from zero3.web.agent import create_agent
from zero3.web.api import create_app
from zero3.web.config import Settings


def tiny_onnx():
    before = helper.make_tensor_value_info("x", TensorProto.FLOAT, ["N", 2])
    after = helper.make_tensor_value_info("y", TensorProto.FLOAT, ["N", 2])
    op = helper.make_node("Neg", ["x"], ["y"])
    graph = helper.make_graph([op], "negate", [before], [after])
    return helper.make_model(
        graph, ir_version=8, opset_imports=[helper.make_opsetid("", 17)]
    ).SerializeToString()


def sample(shape=(1, 2)):
    stream = io.BytesIO()
    np.savez(stream, x=np.arange(np.prod(shape), dtype=np.float32).reshape(shape) - 2)
    stream.seek(0)
    return stream


@contextmanager
def board(settings):
    server = make_server("127.0.0.1", 0, create_agent(settings), threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


class ConsoleTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dataset = self.root / "samples"
        self.dataset.mkdir()
        self.app = self.setup_manager(self.root / "state")
        self.client = self.app.test_client()

    def setup_manager(self, home, url="", token=""):
        app = create_app(Settings(home, self.dataset, url, token))
        self.addCleanup(app.extensions["zero_tasks"].pool.shutdown)
        return app

    def upload(self, client=None, version="v1", **extra):
        client = client or self.client
        data = dict(
            name="张量模型",
            version=version,
            backend="cpu",
            artifact=(io.BytesIO(tiny_onnx()), "model.onnx"),
            **extra,
        )
        response = client.post("/api/models", data=data)
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return response.json

    def start(self, model, client=None):
        client = client or self.client
        response = client.post("/api/deployments", json={"model_id": model["id"], "backend": "cpu"})
        self.assertEqual(response.status_code, 201, response.json)
        url = "/api/deployments/" + response.json["id"]
        self.assertEqual(client.post(url + "/start", json={"backend": "cpu"}).status_code, 200)
        return url

    def wait(self, key):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            result = self.client.get("/api/jobs/" + key).json
            if result["status"] in ("succeeded", "failed"):
                return result
            time.sleep(0.02)
        self.fail("后台任务超时")

    def test_reference_onnx_reads_ordered_tensor_info_without_registering_a_model(self):
        def tensor(name, shape):
            return helper.make_tensor_value_info(name, TensorProto.FLOAT, shape)

        bias = helper.make_tensor("bias", TensorProto.FLOAT, [], [1.0])
        graph = helper.make_graph(
            [helper.make_node("Add", ["iq", "bias"], ["scores"]), helper.make_node("Identity", ["scale"], ["gain"])],
            "reference", [tensor("iq", ["N", 2]), tensor("bias", []), tensor("scale", [])],
            [tensor("gain", []), tensor("scores", ["N", 2])], [bias],
        )
        blob = helper.make_model(graph, ir_version=8, opset_imports=[helper.make_opsetid("", 17)])
        response = self.client.post("/api/models/inspect-onnx", data={"onnx": (io.BytesIO(blob.SerializeToString()), "source.onnx")})
        self.assertEqual(response.status_code, 200, response.json)
        spec = response.json
        self.assertEqual(spec["inputs"], [{"name": "iq", "dtype": "float32", "shape": ["N", 2]}, {"name": "scale", "dtype": "float32", "shape": []}])
        self.assertEqual([tensor["name"] for tensor in spec["outputs"]], ["gain", "scores"])
        self.assertEqual(self.client.get("/api/models").json, [])
        spec["inputs"][0]["shape"] = [128, 2]
        registered = self.client.post("/api/models", data={
            "name": "RKNN", "version": "1", "backend": "npu",
            "artifact": (io.BytesIO(b"registry-fixture"), "test.rknn"), "io": json.dumps(spec),
        })
        self.assertEqual(registered.status_code, 201, registered.json)
        self.assertEqual(registered.json["backend_io"], {"npu": spec})

    def test_reference_errors_and_existing_rknn_import_without_explicit_spec(self):
        for filename in ("bad.onnx", "wrong.rknn", ""):
            result = self.client.post("/api/models/inspect-onnx", data={"onnx": (io.BytesIO(b"invalid"), filename)})
            self.assertEqual(result.status_code, 400)
            self.assertTrue(result.json["error"])
        self.assertEqual(self.client.get("/api/models").json, [])
        cpu = self.upload()
        result = self.client.post("/api/models", data={
            "name": cpu["name"], "version": cpu["version"], "backend": "npu",
            "artifact": (io.BytesIO(b"registry-fixture"), "test.rknn"),
        })
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(result.json["backend_io"]["npu"], cpu["io"])

    def test_model_media_reference_lifecycle_and_history(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 30"><text x="0" y="20">Input</text></svg>'
        m = self.upload(icon=(io.BytesIO(svg), "icon.svg"), graph=(io.BytesIO(svg), "graph.svg"))
        m2 = self.upload(version="v2")
        self.assertTrue(m2["icon_url"])
        self.assertIsNone(m2["graph_url"])
        with self.client.get(m["graph_url"]) as image:
            self.assertEqual(image.data, svg)
            self.assertIn("sandbox", image.headers["Content-Security-Policy"])
        url = self.start(m)
        self.assertEqual(self.client.delete("/api/models/" + m["id"]).status_code, 409)
        self.assertEqual(self.client.delete(url).status_code, 409)
        result = self.client.post(url + "/infer", data={"file": (sample(), "s.npz")}).json
        self.assertEqual(result["inputs"][0]["values"], [-2, -1])
        self.assertEqual(result["outputs"][0]["values"], [2, 1])
        bad = self.client.post(url + "/infer", data={"file": (sample((1, 3)), "bad.npz")})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.post(url + "/stop", json={}).status_code, 200)
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertEqual(self.client.delete("/api/models/" + m["id"]).status_code, 204)
        self.assertEqual(len(self.client.get("/api/models").json), 1)
        with self.client.get(m2["icon_url"]) as icon:
            self.assertEqual(icon.data, svg)
        logs = self.client.get(
            "/api/logs", query_string={"level": "ERROR", "model_id": m["id"]}
        ).json
        self.assertTrue({"inference", "debug", "delete"}.issubset({line["stage"] for line in logs}))

    def test_batch_partial_failure_full_report_and_path_scope(self):
        url = self.start(self.upload())
        (self.dataset / "good.npz").write_bytes(sample().getvalue())
        (self.dataset / "bad.npz").write_bytes(sample((1, 4)).getvalue())
        job = self.client.post(url + "/dataset", json={"path": str(self.dataset)}).json
        job = self.wait(job["id"])
        self.assertEqual(job["status"], "succeeded")
        result = job["result"]
        self.assertEqual((result["total"], result["passed"], result["failed"]), (2, 1, 1))
        self.assertEqual(result["preview"]["outputs"][0]["values"], [2, 1])
        with self.client.get(result["report_url"]) as report:
            rows = [json.loads(line) for line in report.data.splitlines()]
            self.assertEqual([r["name"] for r in rows], ["bad.npz", "good.npz"])
        all_bad = self.wait(self.client.post(url + "/dataset", json={"path": "bad.npz"}).json["id"])
        self.assertEqual(all_bad["status"], "failed")
        with self.client.get(all_bad["result"]["report_url"]) as r:
            self.assertEqual(r.status_code, 200)
        outside = self.wait(
            self.client.post(url + "/dataset", json={"path": str(self.root)}).json["id"]
        )
        self.assertEqual(outside["status"], "failed")
        self.assertIn("根目录", outside["error"])
        self.assertTrue(self.client.get("/api/logs?stage=dataset&level=ERROR").json)

    def test_running_batch_protects_its_instance_until_completion(self):
        url = self.start(self.upload())
        (self.dataset / "sample.npz").write_bytes(sample().getvalue())
        target = self.app.extensions["zero_tasks"].deps.target
        infer = target.infer
        started, finish = threading.Event(), threading.Event()

        def hold_inference(key, source):
            started.set()
            if not finish.wait(5):
                raise TimeoutError("测试未释放推理。")
            return infer(key, source)

        with patch.object(target, "infer", hold_inference):
            job = self.client.post(url + "/dataset", json={"path": str(self.dataset)}).json
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.client.post(url + "/stop", json={}).status_code, 409)
                self.assertEqual(self.client.delete(url).status_code, 409)
                second = self.client.post(url + "/dataset", json={"path": str(self.dataset)})
                self.assertEqual(second.status_code, 409)
            finally:
                finish.set()
            self.assertEqual(self.wait(job["id"])["status"], "succeeded")
        self.assertEqual(self.client.post(url + "/stop", json={}).status_code, 200)

    def test_unavailable_converter_and_download_contract(self):
        with self.client.get("/api/template/model.py") as template:
            text = template.get_data(as_text=True)
            self.assertIn("def build_model(", text)
        # Control the environmental failure without executing submitted source.
        with patch("zero3.web.conversion.jobs.run_onnx", side_effect=RuntimeError("转换引擎不可用")):
            response = self.client.post(
                "/api/conversions/onnx",
                data={
                    "name": "模板",
                    "version": "v1",
                    "source": text,
                    "weights": (io.BytesIO(b"fixture"), "weights.pth"),
                },
            )
            self.assertEqual(response.status_code, 202)
            first = self.wait(response.json["id"])
        self.assertEqual(first["status"], "failed")
        self.assertIsNone(first["download_url"])
        self.assertEqual(self.client.get("/api/jobs/" + first["id"] + "/download").status_code, 409)
        self.assertEqual(
            self.client.post("/api/conversions/rknn", data={"source_job": first["id"]}).status_code,
            409,
        )
        self.assertIn(
            "转换引擎不可用",
            self.client.get("/api/logs?stage=conversion&q=引擎").json[0]["message"],
        )

    def test_two_stage_artifact_handoff_and_immutable_downloads(self):
        # This regression checks HTTP artifact routing; SDK validation is separate.
        raw = tiny_onnx()

        def first_worker(folder):
            (folder / "output.onnx").write_bytes(raw)

        def second_worker(folder):
            self.assertEqual((folder / "input.onnx").read_bytes(), raw)
            (folder / "output.rknn").write_bytes(b"transport-fixture")

        with (
            patch("zero3.web.conversion.jobs.run_onnx", first_worker),
            patch("zero3.web.conversion.jobs.run_rknn", second_worker),
        ):
            first = self.wait(
                self.client.post(
                    "/api/conversions/onnx",
                    data={
                        "name": "x",
                        "version": "1",
                        "source": "# fixture",
                        "weights": (io.BytesIO(b"x"), "x.pt"),
                    },
                ).json["id"]
            )
            second = self.wait(
                self.client.post("/api/conversions/rknn", data={"source_job": first["id"]}).json[
                    "id"
                ]
            )
        with self.client.get(first["download_url"]) as archived:
            self.assertEqual(archived.data, raw)
        with self.client.get(second["download_url"]) as archived:
            self.assertEqual(archived.data, b"transport-fixture")

    def test_paired_board_transport_and_unknown_status(self):
        token = "temporary-integration-test-token"
        with board(Settings(self.root / "board", self.dataset, agent_token=token)) as endpoint:
            remote = self.setup_manager(self.root / "manager", endpoint, token).test_client()
            m = self.upload(remote)
            url = self.start(m, remote)
            result = remote.post(url + "/infer", data={"file": (sample(), "x.npz")})
            self.assertEqual(result.json["outputs"][0]["values"], [2, 1])
            self.assertEqual(remote.get("/api/deployments").json[0]["active_backend"], "cpu")
            self.assertEqual(remote.delete(url).status_code, 409)
            self.assertEqual(remote.post(url + "/stop", json={}).status_code, 200)
            self.assertEqual(remote.delete(url).status_code, 200)
            remote.post("/api/deployments", json={"model_id": m["id"], "backend": "cpu"})
        self.assertEqual(remote.get("/api/deployments").json[0]["status"], "unknown")

    def test_origin_and_import_atomicity(self):
        result = self.client.post("/api/models", headers={"Origin": "https://elsewhere.invalid"})
        self.assertEqual(result.status_code, 403)
        resp = self.client.post(
            "/api/models",
            data={
                "name": "bad",
                "version": "1",
                "backend": "cpu",
                "artifact": (io.BytesIO(b"broken"), "m.onnx"),
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(self.client.get("/api/models").json, [])
        self.assertEqual(list((self.root / "state" / "objects").iterdir()), [])
