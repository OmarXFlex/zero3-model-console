"""Deployment lifecycle with backend preferences and batch-test leases."""

import threading
from contextlib import contextmanager
from uuid import NAMESPACE_URL, uuid5

from .config import ServiceError, backend_name
from .storage import now

JOIN = """SELECT d.*,m.name,m.version FROM deployments d JOIN models m ON m.id=d.model_id"""


class Deployments:
    def __init__(self, store, registry, target):
        self.store, self.registry, self.target = store, registry, target
        self.guard = threading.RLock()
        self.batches = set()
        self._phase_guard = threading.Lock()
        self._phase = {}

    @contextmanager
    def transition(self, key, status):
        with self._phase_guard:
            self._phase[key] = status
        try:
            yield
        finally:
            with self._phase_guard:
                self._phase.pop(key, None)

    def row(self, key):
        return self.store.one(JOIN + " WHERE d.id=?", (key,), "部署实例不存在。")

    def list(self):
        rows = self.store.all(JOIN + " ORDER BY d.created DESC")
        state = self.target.state()
        with self._phase_guard:
            phases = self._phase.copy()
        for row in rows:
            active = state["active"].get(row["id"])
            row["active_backend"] = active
            row["status"] = (
                "unknown"
                if not state["online"]
                else "running"
                if active
                else "failed"
                if row["error"]
                else "stopped"
            )
            if state["online"] and row["id"] in phases:
                row["status"] = phases[row["id"]]
            if not state["online"]:
                row["error"] = state.get("error", "设备离线。")
        return rows

    def put(self, mid, backend):
        backend = backend_name(backend)
        with self.guard:
            model = self.registry.model(mid)
            path, _ = self.registry.artifact(mid, backend)
            key = uuid5(NAMESPACE_URL, "zero-web:deployment:" + mid).hex
            self.check_idle(key)
            self.target.stage(key, backend, path)
            with self.store.connect(write=True) as db:
                db.execute(
                    """INSERT INTO deployments(id,model_id,backend,created) VALUES(?,?,?,?)
                    ON CONFLICT(model_id) DO UPDATE SET backend=excluded.backend,error=NULL""",
                    (key, mid, backend, now()),
                )
            self.store.log(
                "deploy", "INFO", f"已部署文件，下次启动使用 {backend.upper()}。", model, key
            )
            return self.row(key)

    def check_idle(self, key):
        if key in self.batches:
            raise ServiceError("此实例正在执行数据集任务，完成后可更改部署。", 409)

    def control(self, key, action, backend=None):
        with self.guard:
            row = self.row(key)
            self.check_idle(key)
            if action == "start":
                backend = backend_name(backend or row["backend"])
                path, io = self.registry.artifact(row["model_id"], backend)
                try:
                    with self.transition(key, "starting"):
                        self.target.start(key, backend, path, io)
                except Exception as exc:
                    with self.store.connect(write=True) as db:
                        db.execute("UPDATE deployments SET error=? WHERE id=?", (str(exc), key))
                    raise
                with self.store.connect(write=True) as db:
                    db.execute(
                        "UPDATE deployments SET backend=?,error=NULL WHERE id=?", (backend, key)
                    )
                message = "已启动 " + backend.upper() + " 推理会话。"
            elif action == "stop":
                with self.transition(key, "stopping"):
                    self.target.stop(key)
                with self.store.connect(write=True) as db:
                    db.execute("UPDATE deployments SET error=NULL WHERE id=?", (key,))
                message = "已停止会话并释放运行资源。"
            elif action == "delete":
                self.target.remove(key)
                with self.store.connect(write=True) as db:
                    db.execute("DELETE FROM deployments WHERE id=?", (key,))
                message = "已移除部署实例。"
            else:
                raise ValueError("未知部署操作。")
            self.store.log("delete" if action == "delete" else "deploy", "INFO", message, row, key)
        return {"id": key, "message": message}

    def batch_model(self, key):
        with self.guard:
            row = self.row(key)
            self.check_idle(key)
            state = self.target.state()
            if not state["online"] or not state["active"].get(key):
                raise ServiceError("请先连接目标设备并启动该模型。", 409)
            return row

    def acquire_batch(self, key):
        with self.guard:
            row = self.batch_model(key)
            self.batches.add(key)
            return row

    def release_batch(self, key):
        with self.guard:
            self.batches.discard(key)

    def infer(self, key, source, row=None):
        row = row or self.row(key)
        try:
            return self.target.infer(key, source)
        except Exception as exc:
            self.store.log("inference", "ERROR", str(exc), row, key)
            raise
