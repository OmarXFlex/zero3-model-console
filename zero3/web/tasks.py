"""Persistent conversion and dataset inference jobs."""

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .config import required
from .conversion.jobs import ConversionJobs
from .dataset_jobs import evaluate_dataset
from .dataset_uploads import MAX_BYTES, MAX_FILES, STAGING_PREFIX, stage_uploads
from .edge_runtime import iter_samples
from .storage import now


class Tasks:
    def __init__(self, store, registry, deployments, dataset_root):
        self.store = store
        self.deps = deployments
        self.dataset_root = dataset_root
        self.converter = ConversionJobs(store, registry, deployments.guard)
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="zero-job")
        # A process may stop between receiving files and inserting the queued job.
        for staging in store.jobs.glob(STAGING_PREFIX + "*"):
            if staging.is_dir() and not staging.is_symlink():
                shutil.rmtree(staging)
        interrupted = store.all("SELECT * FROM jobs WHERE status IN ('queued','running')")
        for job in interrupted:
            if job["kind"] == "dataset":
                (store.jobs / job["id"] / "samples.partial").unlink(missing_ok=True)
            self._finish(job["id"], "failed", error="管理服务已重启，请重新提交任务。")
            store.log(
                "dataset" if job["kind"] == "dataset" else "conversion",
                "ERROR",
                "任务因管理服务重启而中断。",
                job,
                job_id=job["id"],
            )

    def _finish(self, key, status, result=None, error=None):
        with self.store.connect(write=True) as db:
            db.execute(
                "UPDATE jobs SET status=?,result=?,error=? WHERE id=?",
                (
                    status,
                    json.dumps(result, ensure_ascii=False, allow_nan=False)
                    if result is not None
                    else None,
                    error,
                    key,
                ),
            )

    def _queue(self, key, kind, model, execute, cleanup=None):
        with self.store.connect(write=True) as db:
            db.execute(
                "INSERT INTO jobs(id,kind,model_id,name,version,status,created) VALUES(?,?,?,?,?,'queued',?)",
                (
                    key,
                    kind,
                    model.get("model_id", model.get("id")),
                    model["name"],
                    model["version"],
                    now(),
                ),
            )
        stage = "dataset" if kind == "dataset" else "conversion"

        def work():
            result, error, status, level, message = None, None, "succeeded", "INFO", "任务完成。"
            try:
                self._finish(key, "running")
                result = execute()
                if kind == "dataset" and result["failed"]:
                    message = f"共 {result['total']} 个样本，{result['failed']} 个推理失败。"
                    level = "WARNING"
                    if not result["passed"]:
                        status, level, error = "failed", "ERROR", message
            except Exception as exc:  # noqa: BLE001 - workers must report converter and driver failures.
                message = str(exc) or type(exc).__name__
                status, level, error = "failed", "ERROR", message[:16000]
            finally:
                guard = self.deps.guard if cleanup else nullcontext()
                with guard:
                    try:
                        if cleanup:
                            cleanup()
                    except OSError as exc:
                        status, level = "failed", "ERROR"
                        error = message = f"清理任务临时文件失败：{exc}"
                    self.store.log(stage, level, message, model, job_id=key)
                    self._finish(key, status, result=result, error=error)

        try:
            queued = self.store.job(key)
            self.pool.submit(work)
        except Exception as exc:
            self._finish(key, "failed", error=str(exc))
            raise
        return queued

    def conversions(self, kind, form, files):
        key = uuid4().hex
        folder = self.store.jobs / key
        folder.mkdir()
        try:
            model, execute = self.converter.prepare(folder, kind, form, files)
            return self._queue(key, kind, model, execute)
        except Exception:
            shutil.rmtree(folder)
            raise

    def download(self, key):
        return self.converter.download(key)

    def dataset(self, dep_id, path=None, *, uploads=None, max_files=MAX_FILES, max_bytes=MAX_BYTES):
        if uploads is None:
            path = required(path, "本机数据集路径", 4096)
        key = uuid4().hex
        model = self.deps.acquire_batch(dep_id)
        staging = None

        def cleanup():
            try:
                if staging is not None:
                    staging.cleanup()
            finally:
                self.deps.release_batch(dep_id)

        try:
            if uploads is None:
                samples = (
                    (str(sample.relative_to(self.dataset_root)), sample)
                    for sample in iter_samples(path, self.dataset_root)
                )
            else:
                staging = TemporaryDirectory(prefix=STAGING_PREFIX, dir=self.store.jobs)
                samples = stage_uploads(uploads, Path(staging.name), max_files, max_bytes)
            return self._queue(
                key,
                "dataset",
                model,
                lambda: evaluate_dataset(self.store, self.deps, key, dep_id, model, samples),
                cleanup,
            )
        except Exception:
            cleanup()
            raise
