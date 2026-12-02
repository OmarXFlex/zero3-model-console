"""Browser batch uploads through the manager and a separately paired inference agent."""

import io
import json
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from zero3.web.api import create_app
from zero3.web.config import Settings
from zero3.web.dataset_uploads import STAGING_PREFIX
from zero3.web.tests.test_workflows import board, sample, tiny_onnx


class DatasetUploadsTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.datasets = self.root / "server-datasets"
        self.datasets.mkdir()
        self.app = self.manager("local")
        self.tasks = self.app.extensions["zero_tasks"]
        self.client = self.app.test_client()
        self.url = self.start(self.client)

    def manager(self, name, url="", token=""):
        app = create_app(Settings(self.root / name, self.datasets, url, token))
        self.addCleanup(app.extensions["zero_tasks"].pool.shutdown)
        return app

    def start(self, client):
        model = client.post(
            "/api/models",
            data={
                "name": "批测",
                "version": "1",
                "backend": "cpu",
                "artifact": (io.BytesIO(tiny_onnx()), "model.onnx"),
            },
        )
        self.assertEqual(model.status_code, 201, model.json)
        dep = client.post("/api/deployments", json={"model_id": model.json["id"], "backend": "cpu"})
        self.assertEqual(dep.status_code, 201, dep.json)
        url = "/api/deployments/" + dep.json["id"]
        self.assertEqual(client.post(url + "/start", json={}).status_code, 200)
        return url

    def post(self, files, names=None):
        data = {"files": files}
        if names is not None:
            data["display_names"] = json.dumps(names, ensure_ascii=False)
        return self.client.post(
            self.url + "/dataset", data=data, content_type="multipart/form-data"
        )

    def wait(self, posted, client=None, timeout=20):
        self.assertEqual(posted.status_code, 202, posted.json)
        client = client or self.client
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = client.get("/api/jobs/" + posted.json["id"]).json
            if job["status"] in {"succeeded", "failed"}:
                return job
            time.sleep(0.1)
        self.fail("等待上传批测任务超时")

    def test_relative_names_duplicates_errors_and_cleanup(self):
        npy = io.BytesIO()
        np.save(npy, np.array([[3, 4]], dtype=np.float32))
        npy.seek(0)
        names = ["试验/A/同名.npz", "试验/A/同名.npz", "试验/B/同名.npz", "试验/B/数组.NPY"]
        job = self.wait(
            self.post(
                [
                    (sample((1, 3)), "同名.npz"),
                    (sample(), "同名.npz"),
                    (sample(), "同名.npz"),
                    (npy, "数组.NPY"),
                ],
                names,
            )
        )
        self.assertEqual((job["status"], job["progress"]), ("succeeded", 4))
        result = job["result"]
        self.assertEqual((result["passed"], result["failed"], result["preview_index"]), (3, 1, 2))
        self.assertEqual(result["preview_name"], names[1])
        self.assertEqual(result["preview"]["inputs"][0]["values"], [-2, -1])
        self.assertEqual(result["preview"]["outputs"][0]["values"], [2, 1])
        with self.client.get(result["report_url"]) as report:
            rows = [json.loads(line) for line in report.data.splitlines()]
        self.assertEqual([r["name"] for r in rows], names)
        self.assertEqual([r["index"] for r in rows], [1, 2, 3, 4])
        self.assertIn("error", rows[0])
        self.assertIn("elapsed_ms", rows[1])
        logs = self.client.get(
            "/api/logs", query_string={"stage": "dataset", "job_id": job["id"]}
        ).json
        self.assertTrue(any("#1 " + names[0] in row["message"] for row in logs))
        self.assertEqual(list(self.datasets.iterdir()), [])
        self.assertEqual(list(self.tasks.store.jobs.glob(STAGING_PREFIX + "*")), [])
        self.assertEqual(
            [p.name for p in (self.tasks.store.jobs / job["id"]).iterdir()], ["samples.jsonl"]
        )

    def test_invalid_names_and_unsupported_files_do_not_stage(self):
        cases = [
            ("../sample.npz", ["safe/sample.npz"]),
            ("sample.npz", ["/tmp/sample.npz"]),
            ("sample.npz", ["C:/users/sample.npz"]),
            ("sample.npz", ["a/../sample.npz"]),
            ("sample.npz", ["a\\sample.npz"]),
            ("sample.npz", ["a\nsample.npz"]),
            ("sample.npz", ["a/wrong.npz"]),
            ("sample.npz", []),
            ("input.txt", None),
        ]
        for name, names in cases:
            with self.subTest(name=name, names=names):
                self.assertEqual(self.post([(sample(), name)], names).status_code, 400)
        self.assertEqual(self.post([]).status_code, 400)
        self.assertEqual(list(self.tasks.store.jobs.iterdir()), [])
        self.assertFalse(self.tasks.deps.batches)

    def test_multipart_parts_and_combined_byte_limits(self):
        self.app.config.update(DATASET_MAX_FILES=2, DATASET_MAX_BYTES=1024)
        original = self.app.request_class._get_file_stream
        opened = []

        def tracked(request, *args, **kwargs):
            stream = original(request, *args, **kwargs)
            opened.append(stream)
            return stream

        with patch.object(self.app.request_class, "_get_file_stream", tracked):
            for labels in (None, ["s.npz"] * 3):
                with self.subTest(labels=labels):
                    response = self.post([(sample(), "s.npz") for _ in range(3)], labels)
                    self.assertEqual(response.status_code, 413)
                    self.assertIn("最多 2 个样本", response.json["error"])
        self.assertTrue(opened)
        self.assertTrue(all(stream.closed for stream in opened))
        response = self.post([(io.BytesIO(b"x" * 600), "a.npy"), (io.BytesIO(b"x" * 600), "b.npy")])
        self.assertEqual(response.status_code, 413)
        self.assertIn("文件合计", response.json["error"])
        self.assertEqual(list(self.tasks.store.jobs.iterdir()), [])
        self.assertFalse(self.tasks.deps.batches)
        success = self.wait(self.post([(sample(), "s.npz"), (sample(), "s.npz")], ["s.npz"] * 2))
        self.assertEqual(success["result"]["passed"], 2)

    def test_lease_and_cleanup_after_rejected_submission_then_retry(self):
        with (
            patch.object(self.tasks.pool, "submit", side_effect=RuntimeError("任务提交暂停")),
            patch.object(
                self.tasks.deps, "release_batch", wraps=self.tasks.deps.release_batch
            ) as release,
        ):
            rejected = self.post([(sample(), "s.npz")])
            self.assertEqual(rejected.status_code, 400)
            self.assertEqual(release.call_count, 1)
        self.assertFalse(self.tasks.deps.batches)
        self.assertEqual(list(self.tasks.store.jobs.iterdir()), [])
        target = self.tasks.deps.target
        infer = target.infer
        started, finish = threading.Event(), threading.Event()

        def held(key, source):
            started.set()
            if not finish.wait(5):
                raise TimeoutError("测试推理未释放")
            return infer(key, source)

        with patch.object(target, "infer", held):
            batch = self.post([(sample(), "s.npz")], ["本地/s.npz"])
            try:
                self.assertTrue(started.wait(5))
                (staging,) = self.tasks.store.jobs.glob(STAGING_PREFIX + "*")
                self.assertEqual([p.name for p in staging.iterdir()], ["000001.npz"])
                self.assertEqual(self.client.post(self.url + "/stop", json={}).status_code, 409)
                self.assertEqual(self.post([(sample(), "t.npz")]).status_code, 409)
            finally:
                finish.set()
            first = self.wait(batch)
        retry = self.wait(self.post([(sample(), "s.npz")]))
        self.assertNotEqual(retry["id"], first["id"])
        self.assertEqual(retry["result"]["passed"], 1)
        self.assertFalse(staging.exists())
        self.assertEqual(self.client.post(self.url + "/stop", json={}).status_code, 200)

    def test_full_report_and_late_first_valid_sample(self):
        files = [(io.BytesIO(b""), "empty.npy") for _ in range(100)] + [(sample(), "late.npz")]
        # Allow the 101-sample report to finish on emulated ARM board storage.
        result = self.wait(self.post(files), timeout=120)["result"]
        self.assertEqual(result["preview_name"], "late.npz")
        self.assertEqual(result["preview_index"], 101)
        self.assertEqual(len(result["samples"]), 100)
        self.assertTrue(result["samples_truncated"])
        with self.client.get(result["report_url"]) as report:
            self.assertEqual(len(report.data.splitlines()), 101)
        failed = self.wait(self.post([(io.BytesIO(b"invalid"), "bad.npy")]))
        self.assertEqual(failed["status"], "failed")
        self.assertIsNone(failed["result"]["preview"])
        self.assertTrue(failed["result"]["report_url"])
        self.assertEqual(list(self.tasks.store.jobs.glob(STAGING_PREFIX + "*")), [])

    def test_remote_inference_requires_no_shared_dataset_directory(self):
        token = "dataset-upload-test-token"
        with board(
            Settings(self.root / "board", self.root / "absent", agent_token=token)
        ) as endpoint:
            remote = self.manager("remote-manager", endpoint, token).test_client()
            url = self.start(remote)
            submitted = remote.post(url + "/dataset", data={"files": (sample(), "电脑样本.npz")})
            result = self.wait(submitted, remote)["result"]
            self.assertEqual(result["preview"]["outputs"][0]["values"], [2, 1])
            self.assertFalse((self.root / "absent").exists())
        self.assertEqual(list(self.datasets.iterdir()), [])

    def test_restart_cleans_interrupted_uploads_and_partial_report(self):
        staged = self.tasks.store.jobs / (STAGING_PREFIX + "orphan")
        staged.mkdir()
        (staged / "000001.npy").write_bytes(b"interrupted upload")
        job = self.wait(self.post([(sample(), "a.npz")]))
        folder = self.tasks.store.jobs / job["id"]
        (folder / "samples.jsonl").rename(folder / "samples.partial")
        with self.tasks.store.connect(write=True) as db:
            db.execute("UPDATE jobs SET status='running', result=NULL WHERE id=?", (job["id"],))
        self.tasks.pool.shutdown()
        restarted = self.manager("local")
        recovered = restarted.test_client().get("/api/jobs/" + job["id"]).json
        self.assertEqual(recovered["status"], "failed")
        self.assertFalse(staged.exists())
        self.assertFalse((folder / "samples.partial").exists())


if __name__ == "__main__":
    unittest.main()
