"""One runtime target, either in-process or on a paired ZERO 3W."""

import http.client
import json
import platform
import threading
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from .config import ServiceError
from .edge_runtime import available_backends, load_sample, open_session, preview


class LocalTarget:
    def __init__(self):
        self._sessions = {}
        self._guard = threading.Lock()
        self._locks = [threading.RLock() for _ in range(37)]

    def lock(self, key):
        return self._locks[hash(key) % len(self._locks)]

    def state(self):
        with self._guard:
            active = {k: backend for k, (backend, _) in self._sessions.items()}
        return {
            "online": True,
            "name": platform.node() or "本地设备",
            "target": platform.machine(),
            "backends": available_backends(),
            "active": active,
        }

    def stage(self, key, backend, path):
        if not path.is_file():
            raise ServiceError("部署文件不存在。", 404)

    def start(self, key, backend, path, io):
        with self.lock(key):
            entry = self._sessions.get(key)
            if entry:
                if entry[0] == backend:
                    return
                raise ServiceError("请先停止正在运行的实例，再切换后端。", 409)
            if backend not in available_backends():
                raise ServiceError(f"设备缺少 {backend.upper()} 运行库或对应硬件驱动。", 409)
            try:
                session = open_session(path, backend, io)
            except (ValueError, RuntimeError):
                raise
            except Exception as exc:
                raise ServiceError(f"{backend.upper()} 加载模型失败：{exc}", 422) from exc
            with self._guard:
                self._sessions[key] = (backend, session)

    def stop(self, key):
        with self.lock(key):
            entry = self._sessions.get(key)
            if entry:
                try:
                    entry[1].close()
                finally:
                    with self._guard:
                        del self._sessions[key]

    def remove(self, key):
        with self.lock(key):
            if key in self._sessions:
                raise ServiceError("请先停止实例，再移除部署。", 409)

    def infer(self, key, source):
        with self.lock(key):
            entry = self._sessions.get(key)
            if not entry:
                raise ServiceError("实例尚未运行。", 409)
            session = entry[1]
            inputs = load_sample(source, session.io)
            start = perf_counter()
            try:
                outputs = session.run(inputs)
            except (ValueError, RuntimeError):
                raise
            except Exception as exc:
                raise ServiceError(f"{entry[0].upper()} 推理失败：{exc}", 422) from exc
            elapsed = (perf_counter() - start) * 1000
            return {
                "inputs": preview(inputs),
                "outputs": preview(outputs),
                "elapsed_ms": round(elapsed, 3),
            }


class RemoteTarget:
    def __init__(self, url, token):
        self.url = urlsplit(url)
        if self.url.scheme not in ("http", "https") or not self.url.hostname or not token:
            raise ValueError("远端设备需要有效的 ZERO_AGENT_URL 和 ZERO_AGENT_TOKEN。")
        self.token = token

    def request(self, method, route, *, data=None, length=None, timeout=120, missing=False):
        cls = (
            http.client.HTTPSConnection
            if self.url.scheme == "https"
            else http.client.HTTPConnection
        )
        conn = cls(self.url.hostname, self.url.port, timeout=timeout)
        headers = {"Authorization": "Bearer " + self.token}
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        if length is not None:
            headers.update(
                {"Content-Type": "application/octet-stream", "Content-Length": str(length)}
            )
        try:
            conn.request(
                method, self.url.path.rstrip("/") + "/agent" + route, body=data, headers=headers
            )
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status == 404 and missing:
                return False
            payload = json.loads(raw) if raw else {}
            if not isinstance(payload, dict):
                raise ServiceError("板端返回了无效的响应格式。", 502)
            if not 200 <= resp.status < 300:
                raise ServiceError(payload.get("error", "板端请求失败。"), resp.status)
            return payload if method != "HEAD" else True
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
            raise ServiceError(f"无法获取板端响应：{exc}", 503) from exc
        finally:
            conn.close()

    def state(self):
        try:
            state = self.request("GET", "/state", timeout=4)
            state["target"] = "远端 / " + state["target"]
            return state
        except ServiceError as exc:
            return {
                "online": False,
                "name": self.url.hostname,
                "target": "远端",
                "backends": [],
                "active": {},
                "error": str(exc),
            }

    def stage(self, key, backend, path):
        route = f"/instances/{key}/files/{backend}/{path.name}"
        if not self.request("HEAD", route, missing=True):
            with path.open("rb") as f:
                self.request("PUT", route, data=f, length=path.stat().st_size, timeout=600)

    def start(self, key, backend, path, io):
        self.stage(key, backend, path)
        self.request(
            "POST",
            f"/instances/{key}/start",
            data={"backend": backend, "artifact": path.name, "io": io},
        )

    def stop(self, key):
        self.request("POST", f"/instances/{key}/stop", data={})

    def remove(self, key):
        self.request("DELETE", f"/instances/{key}")

    def infer(self, key, source):
        stream = source.open("rb") if isinstance(source, Path) else nullcontext(source)
        with stream as f:
            f.seek(0, 2)
            length = f.tell()
            f.seek(0)
            return self.request("POST", f"/instances/{key}/infer", data=f, length=length)
