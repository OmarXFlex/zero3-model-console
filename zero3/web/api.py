"""HTTP routes for the local management console."""

import hmac
import re
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, g, jsonify, request, send_file
from werkzeug.exceptions import HTTPException

from . import dataset_uploads
from .config import ServiceError, Settings
from .conversion.launcher import converter_environment
from .deployments import Deployments
from .edge_runtime import inspect_onnx
from .registry import Registry, uploaded_file
from .storage import Store
from .target import LocalTarget, RemoteTarget
from .tasks import Tasks


def create_app(settings=None):
    settings = settings or Settings.load()
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config.update(
        MAX_CONTENT_LENGTH=1024**3,
        MAX_FORM_MEMORY_SIZE=2 * 1024**2,
        DATASET_MAX_FILES=dataset_uploads.MAX_FILES,
        DATASET_MAX_BYTES=dataset_uploads.MAX_BYTES,
    )
    if not settings.password:
        app.config["TRUSTED_HOSTS"] = ["localhost", "127.0.0.1", "[::1]"]
    app.json.ensure_ascii = False
    store = Store(settings.directory)
    registry = Registry(store)
    target = (
        RemoteTarget(settings.agent_url, settings.agent_token)
        if settings.agent_url
        else LocalTarget()
    )
    deployments = Deployments(store, registry, target)
    tasks = Tasks(store, registry, deployments, settings.dataset_root)
    app.extensions["zero_tasks"] = tasks

    @app.before_request
    def access():
        if settings.password:
            auth = request.authorization
            if (
                not auth
                or auth.type != "basic"
                or auth.username != "admin"
                or not hmac.compare_digest(
                    (auth.password or "").encode(), settings.password.encode()
                )
            ):
                return (
                    jsonify(error="需要登录管理台。"),
                    401,
                    {"WWW-Authenticate": 'Basic realm="ZERO 3W", charset="UTF-8"'},
                )
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("Origin")
            if (
                origin
                and (
                    urlsplit(origin).netloc != request.host
                    or urlsplit(origin).scheme != request.scheme
                )
            ) or request.headers.get("Sec-Fetch-Site") == "cross-site":
                raise ServiceError("请在管理台页面提交操作。", 403)

    @app.after_request
    def response_policy(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if response.mimetype == "image/svg+xml":
            response.headers["Content-Security-Policy"] = (
                "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
            )
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; object-src 'none'; base-uri 'self'"
            )
        if request.path.startswith("/api/") and response.mimetype == "application/json":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(Exception)
    def failed(exc):
        if isinstance(exc, ServiceError):
            code = exc.status
        elif isinstance(exc, HTTPException):
            code = exc.code
        elif isinstance(exc, (ValueError, FileNotFoundError, ImportError, RuntimeError)):
            code = 400
        else:
            code = 500
            app.logger.exception("管理服务请求失败")
        message = str(exc) or type(exc).__name__
        if code == 500:
            message = "管理服务内部错误，请查看服务终端。"
        if getattr(g, "stage", None):
            store.log(
                g.stage, "ERROR", str(exc), getattr(g, "model", None), getattr(g, "dep", None)
            )
        return jsonify(error=message), code

    def mark(stage, model=None, dep=None):
        g.stage, g.model, g.dep = stage, model, dep

    def body():
        result = request.get_json()
        if not isinstance(result, dict):
            raise ServiceError("请求需要 JSON 对象。")
        return result

    def context(stage, key):
        mark(stage, dep=key)
        g.model = deployments.row(key)
        return g.model

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/models")
    def models():
        return jsonify(registry.models())

    @app.post("/api/models/inspect-onnx")
    def inspect_reference():
        mark("import", {"name": request.form.get("name"), "version": request.form.get("version")})
        reference = uploaded_file(request.files, "onnx")
        if not reference or not reference.filename.lower().endswith(".onnx"):
            raise ServiceError("请选择编译该 RKNN 时使用的单文件 ONNX 模型。")
        return jsonify(inspect_onnx(reference.stream))

    @app.post("/api/models")
    def register():
        mark("import", {"name": request.form.get("name"), "version": request.form.get("version")})
        with deployments.guard:
            model = registry.save(request.form, request.files)
        store.log("import", "INFO", "已登记模型文件。", model)
        return jsonify(model), 201

    @app.patch("/api/models/<key>")
    def edit(key):
        mark("import", registry.model(key))
        with deployments.guard:
            model = registry.save(request.form, request.files, key)
        store.log("import", "INFO", "已更新模型图标或结构图。", model)
        return jsonify(model)

    @app.delete("/api/models/<key>")
    def delete_model(key):
        mark("delete", registry.model(key))
        with deployments.guard:
            model = registry.delete(key)
        store.log("delete", "INFO", "已删除模型版本及其托管文件。", model)
        return "", 204

    @app.get("/api/models/<key>/media/<which>")
    def media(key, which):
        return send_file(registry.media(key, which), conditional=True)

    @app.get("/api/device")
    def device():
        result = target.state()
        result.pop("active", None)
        result["dataset_root"] = str(settings.dataset_root)
        return jsonify(result)

    @app.get("/api/deployments")
    def installed():
        return jsonify(deployments.list())

    @app.post("/api/deployments")
    def deploy():
        mark("deploy")
        values = body()
        g.model = registry.model(values.get("model_id") or "missing")
        return jsonify(deployments.put(g.model["id"], values.get("backend"))), 201

    @app.post("/api/deployments/<key>/start")
    def start(key):
        context("deploy", key)
        return jsonify(deployments.control(key, "start", body().get("backend")))

    @app.post("/api/deployments/<key>/stop")
    def stop(key):
        context("deploy", key)
        return jsonify(deployments.control(key, "stop"))

    @app.delete("/api/deployments/<key>")
    def remove(key):
        context("delete", key)
        return jsonify(deployments.control(key, "delete"))

    @app.post("/api/deployments/<key>/infer")
    def debug(key):
        row = context("debug", key)
        sample = uploaded_file(request.files, "file")
        if not sample:
            raise ServiceError("请上传单输入 NPY 或按输入名保存的 NPZ 样本。")
        result = deployments.infer(key, sample.stream, row)
        store.log("debug", "INFO", f"调试推理完成，用时 {result['elapsed_ms']} ms。", row, key)
        return jsonify(result)

    @app.post("/api/deployments/<key>/dataset")
    def dataset(key):
        context("dataset", key)
        if request.is_json:
            return jsonify(tasks.dataset(key, body().get("path"))), 202
        if request.mimetype != "multipart/form-data":
            raise ServiceError("请使用文件上传表单提交 .npy 或 .npz 样本。", 415)
        max_files, max_bytes = app.config["DATASET_MAX_FILES"], app.config["DATASET_MAX_BYTES"]
        with dataset_uploads.read_form(request, max_files, max_bytes) as uploads:
            job = tasks.dataset(key, uploads=uploads, max_files=max_files, max_bytes=max_bytes)
        return jsonify(job), 202

    @app.post("/api/conversions/<kind>")
    def conversion(kind):
        mark(
            "conversion", {"name": request.form.get("name"), "version": request.form.get("version")}
        )
        return jsonify(tasks.conversions(kind, request.form, request.files)), 202

    @app.get("/api/conversions/environment")
    def conversion_environment():
        return jsonify(converter_environment())

    @app.get("/api/jobs")
    def jobs():
        kind = request.args.get("kind")
        sql = (
            "SELECT id,kind,model_id,name,version,status,progress,error,created FROM jobs"
            + (" WHERE kind=?" if kind else "")
            + " ORDER BY created DESC LIMIT 150"
        )
        rows = store.all(sql, (kind,) if kind else ())
        for job in rows:
            job["download_url"] = (
                f"/api/jobs/{job['id']}/download"
                if job["status"] == "succeeded" and job["kind"] in ("onnx", "rknn")
                else None
            )
        return jsonify(rows)

    @app.get("/api/jobs/<key>")
    def job(key):
        return jsonify(store.job(key))

    @app.get("/api/jobs/<key>/download")
    def download(key):
        path = tasks.download(key)
        job = store.job(key)
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", job["name"] + "-" + job["version"])
        name = name[:150].strip(" .") or "model"
        return send_file(path, as_attachment=True, download_name=name + "." + job["kind"])

    @app.get("/api/jobs/<key>/samples")
    def sample_report(key):
        job = store.job(key)
        if job["kind"] != "dataset" or not (job["result"] or {}).get("report_url"):
            raise ServiceError("尚无完整的数据集报告。", 409)
        return send_file(
            store.jobs / key / "samples.jsonl", as_attachment=True, download_name="samples.jsonl"
        )

    @app.get("/api/template/model.py")
    def template():
        return send_file(
            Path(__file__).parent / "conversion" / "model_template.py",
            mimetype="text/x-python",
            as_attachment=True,
            download_name="model.py",
        )

    @app.get("/api/logs")
    def logs():
        return jsonify(store.logs(request.args))

    return app
