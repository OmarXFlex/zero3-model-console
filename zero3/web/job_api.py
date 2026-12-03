"""HTTP admission, submission and artifact access for background jobs."""

import re
from contextlib import ExitStack, contextmanager

from flask import jsonify, request, send_file

from . import dataset_uploads
from .config import ServiceError
from .job_capacity import FORM_SPACE, RESERVATION_SECONDS


def register_job_routes(app, tasks, mark, context, body):
    def upload_limit(kind):
        return app.config["DATASET_MAX_BYTES" if kind == "dataset" else "MAX_CONTENT_LENGTH"]

    @contextmanager
    def admission(kind, deployment=None):
        token = request.headers.get("X-Job-Reservation")
        limit = upload_limit(kind)
        # A legacy caller sends one request. Reserve before Flask parses its form.
        size = limit if request.content_length is None else min(request.content_length, limit)
        with tasks.admitting(
            kind, token, deployment, 0 if request.is_json else size, limit
        ) as ticket:
            request.max_content_length = min(
                app.config["MAX_CONTENT_LENGTH"], ticket.upload_bytes + FORM_SPACE
            )
            yield ticket

    @app.post("/api/jobs/reservations")
    def reserve_job():
        request.max_content_length = 16 * 1024
        info = body()
        kind = info.get("kind")
        key = tasks.reserve(
            kind,
            info.get("bytes"),
            limit=upload_limit(kind),
            deployment=info.get("deployment_id"),
            first=info.get("source_job"),
            model=info.get("model_id"),
        )
        return jsonify(id=key, ttl_seconds=RESERVATION_SECONDS), 201

    @app.post("/api/jobs/reservations/<key>/renew")
    def renew_reservation(key):
        tasks.capacity.renew(key)
        return "", 204

    @app.delete("/api/jobs/reservations/<key>")
    def cancel_reservation(key):
        tasks.capacity.cancel(key)
        return "", 204

    @app.post("/api/deployments/<key>/dataset")
    def dataset(key):
        context("dataset", key)
        with admission("dataset", key) as ticket:
            if request.is_json:
                job = tasks.dataset(ticket, key, body().get("path"))
            elif request.mimetype == "multipart/form-data":
                count, size = app.config["DATASET_MAX_FILES"], upload_limit("dataset")
                with dataset_uploads.read_form(request, count, size) as uploads:
                    job = tasks.dataset(
                        ticket, key, uploads=uploads, max_files=count, max_bytes=size
                    )
            else:
                raise ServiceError("请使用文件上传表单提交 .npy 或 .npz 样本。", 415)
        return jsonify(job), 202

    @app.post("/api/conversions/<kind>")
    def conversion(kind):
        mark("conversion")
        if kind not in ("onnx", "rknn"):
            raise ServiceError("无此转换步骤。", 404)
        with admission(kind) as ticket:
            form = request.form
            mark("conversion", {"name": form.get("name"), "version": form.get("version")})
            job = tasks.conversions(
                ticket, kind, form, request.files, prebooked="X-Job-Reservation" in request.headers
            )
        return jsonify(job), 202

    @app.get("/api/jobs")
    def jobs():
        return jsonify(tasks.store.list_jobs(request.args.get("kind")))

    @app.get("/api/jobs/<key>")
    def job(key):
        return jsonify(tasks.store.job(key))

    @app.patch("/api/jobs/<key>/retention")
    def set_retention(key):
        return jsonify(tasks.artifacts.pin(key, body().get("pinned")))

    def download_file(key, kinds):
        with ExitStack() as leases:
            path = leases.enter_context(tasks.artifacts.borrow(key, kinds=kinds))
            job = tasks.store.job(key)
            name = "samples.jsonl"
            if job["kind"] != "dataset":
                name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", job["name"] + "-" + job["version"])
                name = (name[:150].strip(" .") or "model") + "." + job["kind"]
            response = send_file(path, as_attachment=True, download_name=name)
            # ClosingIterator releases the lease after the last byte or a client disconnect.
            response.direct_passthrough = False
            response.call_on_close(leases.pop_all().close)
            return response

    @app.get("/api/jobs/<key>/download")
    def download(key):
        return download_file(key, ("onnx", "rknn"))

    @app.get("/api/jobs/<key>/samples")
    def sample_report(key):
        return download_file(key, ("dataset",))
