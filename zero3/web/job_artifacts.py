"""Retention and read leases for completed job outputs, independent of registered models."""

import errno
import logging
import threading
import time
from collections import Counter
from contextlib import contextmanager

from .config import ServiceError
from .job_capacity import integer_setting


class JobArtifacts:
    def __init__(self, store):
        self.store = store
        self.lifetime = 86400 * integer_setting("ZERO_WEB_JOB_KEEP_DAYS", 7)
        self.lock = threading.RLock()
        self.readers = Counter()

    def record(self, db, key):
        db.execute(
            "INSERT INTO job_artifacts(job_id,expires_at) VALUES(?,?)",
            (key, time.time() + self.lifetime),
        )

    def _path(self, job):
        filename = {"onnx": "output.onnx", "rknn": "output.rknn", "dataset": "samples.jsonl"}[
            job["kind"]
        ]
        return self.store.jobs / job["id"] / filename

    def _check(self, job):
        if job["expired"]:
            raise ServiceError("任务文件已到期清理。", 410)
        ready = job["download_url"] or (job.get("result") or {}).get("report_url")
        if not ready:
            raise ServiceError("任务尚无可下载的文件。", 409)
        path = self._path(job)
        if not path.is_file():
            raise ServiceError("任务文件不存在。", 404)
        return path

    @contextmanager
    def borrow(self, key, *, kinds):
        with self.lock:
            job = self.store.job(key)
            if job["kind"] not in kinds:
                raise ServiceError("任务文件类型不匹配。", 409)
            path = self._check(job)
            self.readers[key] += 1
        try:
            yield path
        finally:
            with self.lock:
                self.readers[key] -= 1
                if not self.readers[key]:
                    del self.readers[key]

    def pin(self, key, pinned):
        if not isinstance(pinned, bool):
            raise ServiceError("请指定是否长期保留。")
        with self.lock:
            self._check(self.store.job(key))
            with self.store.connect(write=True) as db:
                db.execute(
                    "INSERT INTO job_artifacts(job_id,pinned,expires_at) VALUES(?,?,?) "
                    "ON CONFLICT(job_id) DO UPDATE SET pinned=excluded.pinned, expires_at=excluded.expires_at",
                    (key, pinned, time.time() + self.lifetime),
                )
            return self.store.job(key)

    def sweep(self):
        with self.lock, self.store.connect(write=True) as db:
            due = db.execute(
                "SELECT j.id,j.kind FROM job_artifacts a JOIN jobs j ON j.id=a.job_id "
                "WHERE a.pinned=0 AND a.expired=0 AND a.expires_at<=? AND NOT EXISTS "
                "(SELECT 1 FROM job_reservations r WHERE r.source_job=j.id)",
                (time.time(),),
            ).fetchall()
            for job in due:
                if self.readers[job["id"]]:
                    continue
                try:
                    path = self._path(job)
                    path.unlink(missing_ok=True)
                    # Old job folders can contain other files; only remove an empty directory.
                    try:
                        path.parent.rmdir()
                    except OSError as exc:
                        if exc.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
                            raise
                except OSError:
                    logging.exception("任务文件 %s 待重试清理", job["id"])
                    continue
                db.execute("UPDATE job_artifacts SET expired=1 WHERE job_id=?", (job["id"],))
