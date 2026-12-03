"""Admission, scheduling and retention across the same HTTP endpoints used by the UI."""

import io
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from zero3.web.api import create_app
from zero3.web.config import Settings
from zero3.web.job_capacity import peak_bytes
from zero3.web.tasks import CONVERSION_INPUTS
from zero3.web.tests.test_workflows import sample, tiny_onnx


class JobLifecycleTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.settings = Settings(base / "state", base)
        self.app = create_app(self.settings)
        self.tasks = self.app.extensions["zero_tasks"]
        self.addCleanup(self.tasks.pool.shutdown)
        self.client = self.app.test_client()

    def reserve(self, kind="onnx", size=1, **parts):
        return self.client.post(
            "/api/jobs/reservations", json={"kind": kind, "bytes": size, **parts}
        )

    def export(self, key=None, weights=b"x"):
        headers = {"X-Job-Reservation": key} if key else {}
        return self.client.post(
            "/api/conversions/onnx",
            headers=headers,
            data={
                "name": "example",
                "version": "1",
                "source": "# fixture",
                "weights": (io.BytesIO(weights), "example.pt"),
            },
        )

    def wait(self, key):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            job = self.client.get("/api/jobs/" + key).json
            if job["status"] in ("failed", "succeeded"):
                return job
            time.sleep(0.02)
        self.fail("job did not finish")

    def start_model(self):
        model = self.client.post(
            "/api/models",
            data={
                "name": "example",
                "version": "1",
                "backend": "cpu",
                "artifact": (io.BytesIO(tiny_onnx()), "model.onnx"),
            },
        ).json
        dep = self.client.post(
            "/api/deployments", json={"model_id": model["id"], "backend": "cpu"}
        ).json["id"]
        self.assertEqual(
            self.client.post(f"/api/deployments/{dep}/start", json={}).status_code, 200
        )
        return dep

    def test_atomic_admission_expiry_and_legacy_capacity(self):
        barrier = threading.Barrier(5)

        def reserve(_):
            barrier.wait(10)
            return self.app.test_client().post(
                "/api/jobs/reservations", json={"kind": "onnx", "bytes": 1}
            )

        with ThreadPoolExecutor(max_workers=5) as pool:
            responses = list(pool.map(reserve, range(5)))
        self.assertEqual(sorted(r.status_code for r in responses), [201] * 4 + [503])
        self.assertEqual(self.export().status_code, 503)
        self.assertEqual(list(self.tasks.store.jobs.iterdir()), [])
        keys = [r.json["id"] for r in responses if r.status_code == 201]
        self.assertEqual(
            self.client.post(f"/api/jobs/reservations/{keys[0]}/renew").status_code, 204
        )
        with self.tasks.store.connect(write=True) as db:
            db.execute("UPDATE job_reservations SET expires_at=0 WHERE id=?", (keys[0],))
        self.assertEqual(self.export(keys[0]).status_code, 409)
        self.assertEqual(self.reserve().status_code, 201)
        self.client.delete("/api/jobs/reservations/" + keys[1])
        self.assertEqual(self.reserve().status_code, 201)

    def test_space_is_reserved_once_across_requests_and_upload_bytes_checked(self):
        disk = SimpleNamespace(free=self.tasks.capacity.free_floor + peak_bytes("onnx", 1, 0))
        with patch("zero3.web.job_capacity.shutil.disk_usage", return_value=disk):
            first = self.reserve()
            self.assertEqual(first.status_code, 201)
            self.assertEqual(self.reserve().status_code, 507)
            self.assertFalse(list(self.tasks.store.jobs.iterdir()))
            self.assertEqual(self.export(first.json["id"], weights=b"xx").status_code, 413)
            self.assertFalse(list(self.tasks.store.jobs.iterdir()))
            self.assertEqual(self.reserve().status_code, 201)

    def test_queued_conversion_leaves_a_worker_for_a_batch(self):
        dep = self.start_model()
        entered, finish = threading.Event(), threading.Event()

        def convert(folder):
            entered.set()
            if not finish.wait(15):
                raise RuntimeError("fixture timed out")
            (folder / "output.onnx").write_bytes(tiny_onnx())

        with patch("zero3.web.conversion.jobs.run_onnx", convert):
            first = self.export(self.reserve().json["id"]).json["id"]
            try:
                self.assertTrue(entered.wait(10))
                second = self.export().json["id"]
                key = self.reserve("dataset", len(sample().getvalue()), deployment_id=dep).json[
                    "id"
                ]
                self.assertEqual(self.reserve("dataset", 1, deployment_id=dep).status_code, 409)
                batch = self.client.post(
                    f"/api/deployments/{dep}/dataset",
                    headers={"X-Job-Reservation": key},
                    data={"files": (sample(), "sample.npz")},
                )
                self.assertEqual(batch.status_code, 202)
                self.assertEqual(self.wait(key)["result"]["passed"], 1)
                self.assertEqual(self.tasks.store.job(second)["status"], "queued")
                self.assertEqual(
                    self.client.post(
                        f"/api/deployments/{dep}/dataset",
                        headers={"X-Job-Reservation": key},
                        data={"files": (sample(), "sample.npz")},
                    ).status_code,
                    409,
                )
            finally:
                finish.set()
            for job in (first, second):
                self.assertEqual(self.wait(job)["status"], "succeeded")
                self.assertEqual(
                    [p.name for p in (self.tasks.store.jobs / job).iterdir()], ["output.onnx"]
                )
        self.assertFalse(self.tasks.store.all("SELECT 1 FROM job_reservations"))

    def test_expired_artifact_waits_for_download_and_reserved_second_step(self):
        with patch(
            "zero3.web.conversion.jobs.run_onnx",
            lambda folder: (folder / "output.onnx").write_bytes(tiny_onnx()),
        ):
            first = self.wait(self.export().json["id"])
        key = first["id"]
        url = f"/api/jobs/{key}/retention"
        self.assertTrue(self.client.patch(url, json={"pinned": True}).json["pinned"])

        def expire():
            with self.tasks.store.connect(write=True) as db:
                db.execute("UPDATE job_artifacts SET expires_at=0 WHERE job_id=?", (key,))
            self.tasks.maintenance()

        expire()
        self.assertFalse(self.tasks.store.job(key)["expired"])
        self.assertFalse(self.client.patch(url, json={"pinned": False}).json["pinned"])
        second = self.reserve("rknn", 0, source_job=key)
        self.assertEqual(second.status_code, 201)
        with self.client.get(first["download_url"], buffered=False) as download:
            expire()
            self.assertFalse(self.tasks.store.job(key)["expired"])
            self.client.delete("/api/jobs/reservations/" + second.json["id"])
            expire()
            self.assertTrue(self.tasks.store.job(key)["download_url"])
            self.assertEqual(download.data, tiny_onnx())
        self.tasks.maintenance()
        self.assertTrue(self.tasks.store.job(key)["expired"])
        self.assertEqual(self.client.get(first["download_url"]).status_code, 410)
        self.assertEqual(self.reserve("rknn", 0, source_job=key).status_code, 410)
        self.assertIsNone(self.client.get("/api/jobs?kind=onnx").json[0]["download_url"])

    def test_restart_releases_unsubmitted_files_and_preserves_legacy_outputs(self):
        with patch(
            "zero3.web.conversion.jobs.run_onnx",
            lambda folder: (folder / "output.onnx").write_bytes(tiny_onnx()),
        ):
            old = self.wait(self.export().json["id"])
        with self.tasks.store.connect(write=True) as db:
            db.execute("DELETE FROM job_artifacts WHERE job_id=?", (old["id"],))
        pending = self.reserve().json["id"]
        orphan = self.tasks.store.jobs / (CONVERSION_INPUTS + pending)
        orphan.mkdir()
        (orphan / "weights.pth").write_bytes(b"fixture")
        self.tasks.pool.shutdown()
        app = create_app(self.settings)
        tasks = app.extensions["zero_tasks"]
        self.addCleanup(tasks.pool.shutdown)
        self.assertFalse(orphan.exists())
        self.assertFalse(tasks.store.all("SELECT id FROM job_reservations"))
        with app.test_client().get(old["download_url"]) as out:
            self.assertEqual(out.data, tiny_onnx())

    def test_expired_batch_report_keeps_statistics_and_registered_model(self):
        dep = self.start_model()
        posted = self.client.post(
            f"/api/deployments/{dep}/dataset", data={"files": (sample(), "iq.npz")}
        )
        job = self.wait(posted.json["id"])
        key = job["id"]
        report = job["result"]["report_url"]
        with self.tasks.store.connect(write=True) as db:
            db.execute("UPDATE job_artifacts SET expires_at=0 WHERE job_id=?", (key,))
        self.tasks.maintenance()
        remaining = self.client.get(f"/api/jobs/{key}").json
        self.assertTrue(remaining["expired"])
        self.assertNotIn("report_url", remaining["result"])
        self.assertEqual(remaining["result"]["passed"], 1)
        self.assertEqual(self.client.get(report).status_code, 410)
        self.assertFalse((self.tasks.store.jobs / key).exists())
        single = self.client.post(
            f"/api/deployments/{dep}/infer", data={"file": (sample(), "iq.npz")}
        )
        self.assertEqual(single.json["outputs"][0]["values"], [2, 1])
