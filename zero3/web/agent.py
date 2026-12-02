"""Board HTTP boundary. Only artifact loading and tensor inference run here."""

import hmac
import os
import re
import shutil
import tempfile
from uuid import uuid4

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from .config import ServiceError, backend_name
from .edge_runtime import validate_io
from .target import LocalTarget


def create_agent(settings):
    if not settings.agent_token:
        raise ValueError("板端服务需要设置 ZERO_AGENT_TOKEN。")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 1024**3
    pool = LocalTarget()
    root = settings.directory / "board-artifacts"
    root.mkdir(parents=True, exist_ok=True)

    @app.before_request
    def authorize():
        supplied = request.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(supplied, ("Bearer " + settings.agent_token).encode()):
            raise ServiceError("设备配对密钥无效。", 403)

    @app.errorhandler(Exception)
    def failed(exc):
        code = exc.code if isinstance(exc, HTTPException) else getattr(exc, "status", 400)
        return jsonify(error=str(exc)), code

    def folder(key):
        if not re.fullmatch("[0-9a-f]{32}", key):
            raise ServiceError("实例标识无效。")
        return root / key

    def file_path(key, backend, name):
        ext = "onnx" if backend_name(backend) == "cpu" else "rknn"
        if not isinstance(name, str) or not re.fullmatch(r"[0-9a-f]{32}\." + ext, name):
            raise ServiceError("板端文件标识无效。")
        return folder(key) / name

    @app.get("/agent/state")
    def state():
        return jsonify(pool.state())

    @app.route("/agent/instances/<key>/files/<backend>/<name>", methods=["HEAD", "PUT"])
    def transfer(key, backend, name):
        dest = file_path(key, backend, name)
        with pool.lock(key):
            if request.method == "HEAD":
                return "", 200 if dest.is_file() else 404
            if dest.is_file():
                return "", 204
            dest.parent.mkdir(exist_ok=True)
            temp = dest.with_suffix("." + uuid4().hex + ".part")
            try:
                with temp.open("xb") as out:
                    shutil.copyfileobj(request.stream, out)
                if not request.content_length or temp.stat().st_size != request.content_length:
                    raise ServiceError("模型文件传输不完整。")
                os.replace(temp, dest)
            finally:
                temp.unlink(missing_ok=True)
        return "", 204

    @app.post("/agent/instances/<key>/start")
    def start(key):
        body = request.get_json()
        path = file_path(key, body.get("backend"), body.get("artifact"))
        pool.start(key, body["backend"], path, validate_io(body["io"]))
        return "", 204

    @app.post("/agent/instances/<key>/stop")
    def stop(key):
        folder(key)
        pool.stop(key)
        return "", 204

    @app.delete("/agent/instances/<key>")
    def remove(key):
        path = folder(key)
        with pool.lock(key):
            pool.remove(key)
            if path.is_dir():
                for artifact in path.iterdir():
                    artifact.unlink()
                path.rmdir()
        return "", 204

    @app.post("/agent/instances/<key>/infer")
    def infer(key):
        folder(key)
        with tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024) as sample:
            shutil.copyfileobj(request.stream, sample)
            sample.seek(0)
            return jsonify(pool.infer(key, sample))

    return app
