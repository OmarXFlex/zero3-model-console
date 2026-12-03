"""Persistent conversion and dataset inference jobs."""

import json
import logging
import re
import shutil
from contextlib import contextmanager, nullcontext

from .config import ServiceError, required
from .conversion.jobs import ConversionJobs
from .dataset_jobs import evaluate_dataset
from .dataset_uploads import MAX_BYTES, MAX_FILES, STAGING_PREFIX, stage_uploads
from .edge_runtime import iter_samples
from .job_artifacts import JobArtifacts
from .job_capacity import JobCapacity
from .job_scheduler import JobScheduler
from .storage import now

CONVERSION_INPUTS = ".conversion-upload-"


class Tasks:
    def __init__(self, store, registry, deployments, dataset_root):
        self.store = store
        self.deps = deployments
        self.dataset_root = dataset_root
        self.artifacts = JobArtifacts(store)
        self.capacity = JobCapacity(store)
        self.converter = ConversionJobs(store, registry, deployments.guard, self.artifacts)
        self._recover()
        self.maintenance()
        self.pool = JobScheduler(self.maintenance)

    def maintenance(self):
        self.capacity.sweep()
        self.artifacts.sweep()
        # A failed unlink or an interrupted upload is safe to retry after its lease ends.
        for prefix in (STAGING_PREFIX, CONVERSION_INPUTS):
            for folder in self.store.jobs.glob(prefix + "*"):
                key = folder.name[len(prefix) :]
                if folder.is_symlink() or not folder.is_dir():
                    continue
                if self.store.all("SELECT 1 FROM job_reservations WHERE id=?", (key,)):
                    continue
                try:
                    shutil.rmtree(folder)
                except FileNotFoundError:
                    pass
                except OSError:
                    logging.exception("下次维护时重试清理 %s", folder.name)

    def _recover(self):
        store = self.store
        interrupted = store.all("SELECT * FROM jobs WHERE status IN ('queued','running')")
        # Includes interrupted submissions that never made it into the jobs table.
        keys = {r["id"] for r in store.all("SELECT id FROM job_reservations")} | {
            j["id"] for j in interrupted
        }
        for key in keys:
            folder = store.jobs / key
            if re.fullmatch("[0-9a-f]{32}", key) and folder.is_dir() and not folder.is_symlink():
                shutil.rmtree(folder)
        for job in interrupted:
            self._finish(job["id"], "failed", error="管理服务已重启，请重新提交任务。")
            store.log(
                "dataset" if job["kind"] == "dataset" else "conversion",
                "ERROR",
                "任务因管理服务重启而中断。",
                job,
                job_id=job["id"],
            )
        with store.connect(write=True) as db:
            db.execute("DELETE FROM job_reservations")

    def reserve(self, kind, size, *, limit, deployment=None, first=None, model=None):
        if kind not in ("onnx", "rknn", "dataset"):
            raise ServiceError("无此任务类型。", 404)
        if type(size) is not int or size < 0:
            raise ServiceError("请提供上传文件的字节数。")
        if size > limit:
            raise ServiceError("文件合计超过本次上传上限。", 413)
        if (first or model) and kind != "rknn":
            raise ServiceError("仅 RKNN 编译可引用已有模型。")
        if kind == "dataset":
            self.deps.batch_model(required(deployment, "部署实例"))
        elif deployment is not None:
            raise ServiceError("转换任务无需部署实例。")
        first = required(first, "源任务") if first is not None else None
        model = required(model, "源模型") if model is not None else None
        with self.converter.reference(first, model) as (path, _):
            return self.capacity.reserve(
                kind, size, deployment, first, model, path.stat().st_size if path else 0
            )

    @contextmanager
    def admitting(self, kind, key, deployment, size, limit):
        if key is None:
            key = self.reserve(kind, size, limit=limit, deployment=deployment)
        ticket = self.capacity.claim(key, kind, deployment)
        try:
            yield ticket
        except BaseException:
            self.capacity.release(key)
            raise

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
            if status in ("succeeded", "failed"):
                if result and ("bytes" in result or result.get("report_url")):
                    self.artifacts.record(db, key)
                db.execute("DELETE FROM job_reservations WHERE id=?", (key,))

    def _queue(self, key, kind, model, execute, cleanup):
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
                guard = self.deps.guard if kind == "dataset" else nullcontext()
                with guard:
                    try:
                        cleanup()
                    except OSError as exc:
                        level = "ERROR" if status == "failed" else "WARNING"
                        message += f" 临时文件将在下次维护时清理：{exc}"
                    try:
                        self.store.log(stage, level, message, model, job_id=key)
                    finally:
                        self._finish(key, status, result=result, error=error)

        try:
            queued = self.store.job(key)
            self.pool.submit(kind, work)
        except Exception as exc:
            self._finish(key, "failed", error=str(exc))
            raise
        return queued

    def conversions(self, ticket, kind, form, files, *, prebooked):
        key = ticket.id
        first, mid = form.get("source_job") or None, form.get("model_id") or None
        if prebooked and (first, mid) != (ticket.source_job, ticket.source_model):
            raise ServiceError("上传使用的 ONNX 来源与预约不一致。", 409)
        folder = self.store.jobs / (CONVERSION_INPUTS + key)
        folder.mkdir()
        try:
            with self.converter.reference(first, mid) as (source, metadata):
                if source:
                    self.capacity.size_source(ticket, kind, source.stat().st_size)
                model, execute = self.converter.prepare(
                    folder, kind, form, files, ticket.upload_bytes, source, metadata
                )
            self.capacity.staged(key, sum(path.stat().st_size for path in folder.iterdir()))

            def cleanup():
                shutil.rmtree(folder)

            def publish():
                result = execute()
                output = "output." + kind
                destination = self.store.jobs / key
                destination.mkdir()
                (folder / output).replace(destination / output)
                return result

            return self._queue(key, kind, model, publish, cleanup)
        except Exception:
            shutil.rmtree(folder)
            raise

    def dataset(
        self, ticket, dep_id, path=None, *, uploads=None, max_files=MAX_FILES, max_bytes=MAX_BYTES
    ):
        if uploads is None:
            path = required(path, "本机数据集路径", 4096)
        key = ticket.id
        model = self.deps.acquire_batch(dep_id)
        staging = None

        def cleanup():
            try:
                if staging is not None:
                    shutil.rmtree(staging)
            finally:
                self.deps.release_batch(dep_id)

        try:
            if uploads is None:
                samples = (
                    (str(sample.relative_to(self.dataset_root)), sample)
                    for sample in iter_samples(path, self.dataset_root)
                )
            else:
                staging = self.store.jobs / (STAGING_PREFIX + key)
                staging.mkdir()
                samples = stage_uploads(
                    uploads, staging, max_files, min(max_bytes, ticket.upload_bytes)
                )
                self.capacity.staged(key, sum(path.stat().st_size for _, path in samples))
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
