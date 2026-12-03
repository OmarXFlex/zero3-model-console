"""SQLite metadata and immutable, application-owned upload files."""

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .config import ServiceError


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


SCHEMA = """
CREATE TABLE IF NOT EXISTS families(name TEXT PRIMARY KEY, icon TEXT);
CREATE TABLE IF NOT EXISTS models(
 id TEXT PRIMARY KEY, name TEXT NOT NULL REFERENCES families(name), version TEXT NOT NULL,
 graph TEXT, created TEXT NOT NULL, UNIQUE(name,version));
CREATE TABLE IF NOT EXISTS artifacts(
 model_id TEXT NOT NULL REFERENCES models(id) ON DELETE CASCADE, backend TEXT NOT NULL,
 object TEXT NOT NULL, io TEXT NOT NULL, PRIMARY KEY(model_id,backend));
CREATE TABLE IF NOT EXISTS deployments(
 id TEXT PRIMARY KEY, model_id TEXT NOT NULL UNIQUE REFERENCES models(id), backend TEXT NOT NULL,
 error TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, model_id TEXT, name TEXT NOT NULL, version TEXT NOT NULL,
 status TEXT NOT NULL, progress INTEGER NOT NULL DEFAULT 0, result TEXT, error TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS job_reservations(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, deployment_id TEXT UNIQUE, upload_bytes INTEGER NOT NULL,
 source_job TEXT, source_model TEXT, remaining_bytes INTEGER NOT NULL, expires_at REAL);
CREATE TABLE IF NOT EXISTS job_artifacts(
 job_id TEXT PRIMARY KEY REFERENCES jobs(id), expires_at REAL NOT NULL,
 pinned INTEGER NOT NULL DEFAULT 0, expired INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS artifact_expiry ON job_artifacts(pinned,expired,expires_at);
CREATE TABLE IF NOT EXISTS logs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, stage TEXT NOT NULL, level TEXT NOT NULL,
 model_id TEXT, name TEXT, version TEXT, deployment_id TEXT, job_id TEXT, message TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS logs_model ON logs(model_id,id);
CREATE INDEX IF NOT EXISTS logs_stage ON logs(stage,level,id);
"""


class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.objects = self.root / "objects"
        self.jobs = self.root / "jobs"
        for folder in (self.objects, self.jobs):
            folder.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.root / "state.sqlite3", timeout=20)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def all(self, sql, args=()):
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, args)]

    def one(self, sql, args=(), message="记录不存在。"):
        rows = self.all(sql, args)
        if not rows:
            raise ServiceError(message, 404)
        return rows[0]

    def object_path(self, name):
        if not name or Path(name).name != name:
            raise ValueError("无效的存储标识。")
        return self.objects / name

    def put(self, upload, suffix):
        name = uuid4().hex + suffix
        path = self.object_path(name)
        try:
            upload.save(path)
            if not path.stat().st_size:
                raise ServiceError("上传文件为空。")
            return name
        except BaseException:
            self.discard(name)
            raise

    def discard(self, name):
        if name:
            try:
                self.object_path(name).unlink(missing_ok=True)
            except OSError:
                logging.getLogger(__name__).warning("待清理的存储文件 %s", name)

    def log(self, stage, level, message, model=None, deployment_id=None, job_id=None):
        m = model or {}
        with self.connect(write=True) as db:
            model_id = m.get("model_id", m.get("id"))
            if model_id is None and m.get("name") and m.get("version"):
                match = db.execute(
                    "SELECT id FROM models WHERE name=? AND version=?", (m["name"], m["version"])
                ).fetchone()
                model_id = match[0] if match else None
            db.execute(
                "INSERT INTO logs(created,stage,level,model_id,name,version,deployment_id,job_id,message) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    now(),
                    stage,
                    level,
                    model_id,
                    m.get("name"),
                    m.get("version"),
                    deployment_id,
                    job_id,
                    str(message)[:16000],
                ),
            )

    def logs(self, query):
        terms, args = [], []
        for key in ("model_id", "stage", "level", "job_id", "deployment_id"):
            if query.get(key):
                terms.append(key + "=?")
                args.append(query[key])
        if query.get("q"):
            terms.append(
                "instr(lower(coalesce(name,'') || ' ' || coalesce(version,'') || ' ' || message),lower(?))>0"
            )
            args.append(query["q"])
        if query.get("before"):
            try:
                args.append(int(query["before"]))
            except ValueError as exc:
                raise ServiceError("日志游标无效。") from exc
            terms.append("id<?")
        where = " WHERE " + " AND ".join(terms) if terms else ""
        return self.all("SELECT * FROM logs" + where + " ORDER BY id DESC LIMIT 500", args)

    def job_progress(self, key, count):
        with self.connect(write=True) as db:
            db.execute("UPDATE jobs SET progress=? WHERE id=?", (count, key))

    @staticmethod
    def attach_download(job):
        downloadable = job["kind"] in ("onnx", "rknn") and job["status"] == "succeeded" and not job["expired"]
        job["download_url"] = f"/api/jobs/{job['id']}/download" if downloadable else None
        if job["expired"] and job.get("result"):
            job["result"].pop("report_url", None)
        return job

    def list_jobs(self, kind=None):
        where = " WHERE kind=?" if kind else ""
        rows = self.all(
            "SELECT id,kind,model_id,name,version,status,progress,error,created,expires_at,pinned,expired "
            "FROM jobs LEFT JOIN job_artifacts ON job_id=id"
            + where + " ORDER BY created DESC LIMIT 150",
            (kind,) if kind else (),
        )
        return [self.attach_download(job) for job in rows]

    def job(self, key):
        job = self.one(
            "SELECT jobs.*,expires_at,pinned,expired FROM jobs LEFT JOIN job_artifacts ON job_id=id WHERE id=?",
            (key,), "任务不存在。",
        )
        job["result"] = json.loads(job["result"]) if job["result"] else None
        return self.attach_download(job)
