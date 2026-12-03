"""Atomic admission for uploads, queued work and running jobs on one data volume."""

import os
import shutil
import time
from dataclasses import dataclass
from typing import Optional
from uuid import uuid4

from .config import ServiceError

MIB = 1024**2
FORM_SPACE = 8 * MIB
REPORT_LIMIT = 32 * MIB
CONTAINER_FILE_LIMIT = 2**31 - 1
RESERVATION_SECONDS = 15 * 60


def integer_setting(name, default, minimum=1):
    try:
        value = int(os.environ.get(name, default))
    except ValueError as exc:
        raise ValueError(f"{name} 需要整数。") from exc
    if value < minimum:
        raise ValueError(f"{name} 必须至少为 {minimum}。")
    return value


def output_limit(input_bytes):
    floor = integer_setting("ZERO_WEB_OUTPUT_MIN_MIB", 64) * MIB
    return min(CONTAINER_FILE_LIMIT, max(floor, 2 * input_bytes))


def peak_bytes(kind, upload, source):
    # HTTP buffering, multipart spooling, staged input, and the conversion worker copy
    # can briefly overlap. SQLite/report overhead also needs room for small jobs.
    if kind == "dataset":
        return 3 * upload + FORM_SPACE + 2 * REPORT_LIMIT
    inputs = upload + source + FORM_SPACE
    return 2 * (upload + FORM_SPACE) + 2 * inputs + output_limit(inputs)


@dataclass(frozen=True)
class Ticket:
    id: str
    upload_bytes: int
    source_job: Optional[str]
    source_model: Optional[str]


class JobCapacity:
    def __init__(self, store):
        self.store = store
        self.max_jobs = integer_setting("ZERO_WEB_MAX_JOBS", 4)
        self.free_floor = integer_setting("ZERO_WEB_MIN_FREE_MIB", 512, 0) * MIB

    def _check_space(self, db, key, needed):
        held = db.execute(
            "SELECT coalesce(sum(remaining_bytes),0) FROM job_reservations WHERE id<>?", (key,)
        ).fetchone()[0]
        available = shutil.disk_usage(self.store.jobs).free - self.free_floor - held
        if needed > available:
            missing = (needed - available + MIB - 1) // MIB
            raise ServiceError(f"任务盘空间不足，还需释放 {missing} MiB 后重试。", 507)

    def reserve(
        self, kind, upload, deployment=None, source_job=None, source_model=None, source_size=0
    ):
        key = uuid4().hex
        needed = peak_bytes(kind, upload, source_size)
        with self.store.connect(write=True) as db:
            now = time.time()
            db.execute("DELETE FROM job_reservations WHERE expires_at<=?", (now,))
            if (
                deployment
                and db.execute(
                    "SELECT 1 FROM job_reservations WHERE deployment_id=?", (deployment,)
                ).fetchone()
            ):
                raise ServiceError("此实例已有批测任务或上传预约。", 409)
            if db.execute("SELECT count(*) FROM job_reservations").fetchone()[0] >= self.max_jobs:
                raise ServiceError(f"已受理 {self.max_jobs} 个任务，请稍后重试。", 503)
            self._check_space(db, key, needed)
            db.execute(
                "INSERT INTO job_reservations VALUES(?,?,?,?,?,?,?,?)",
                (
                    key,
                    kind,
                    deployment,
                    upload,
                    source_job,
                    source_model,
                    needed,
                    now + RESERVATION_SECONDS,
                ),
            )
        return key

    def claim(self, key, kind, deployment):
        with self.store.connect(write=True) as db:
            row = db.execute(
                "SELECT * FROM job_reservations WHERE id=? AND kind=? AND deployment_id IS ? AND expires_at>?",
                (key, kind, deployment, time.time()),
            ).fetchone()
            if not row:
                raise ServiceError("预约已过期、已使用或与本次任务不匹配，请重新提交。", 409)
            db.execute("UPDATE job_reservations SET expires_at=NULL WHERE id=?", (key,))
        return Ticket(key, row["upload_bytes"], row["source_job"], row["source_model"])

    def renew(self, key):
        with self.store.connect(write=True) as db:
            now = time.time()
            changed = db.execute(
                "UPDATE job_reservations SET expires_at=? WHERE id=? AND expires_at>?",
                (now + RESERVATION_SECONDS, key, now),
            ).rowcount
            if not changed:
                raise ServiceError("预约已到期或已提交。", 409)

    def cancel(self, key):
        with self.store.connect(write=True) as db:
            db.execute("DELETE FROM job_reservations WHERE id=? AND expires_at IS NOT NULL", (key,))

    def size_source(self, ticket, kind, size):
        needed = peak_bytes(kind, ticket.upload_bytes, size)
        with self.store.connect(write=True) as db:
            held = db.execute(
                "SELECT remaining_bytes FROM job_reservations WHERE id=?", (ticket.id,)
            ).fetchone()[0]
            if needed > held:
                self._check_space(db, ticket.id, needed)
                db.execute(
                    "UPDATE job_reservations SET remaining_bytes=? WHERE id=?", (needed, ticket.id)
                )

    def staged(self, key, written):
        # These bytes are now reflected in filesystem free space.
        with self.store.connect(write=True) as db:
            db.execute(
                "UPDATE job_reservations SET remaining_bytes=max(0,remaining_bytes-?) WHERE id=?",
                (written, key),
            )

    def release(self, key):
        with self.store.connect(write=True) as db:
            db.execute("DELETE FROM job_reservations WHERE id=?", (key,))

    def sweep(self):
        with self.store.connect(write=True) as db:
            db.execute("DELETE FROM job_reservations WHERE expires_at<=?", (time.time(),))
