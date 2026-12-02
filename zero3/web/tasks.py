"""Persistent jobs for conversion and testing a host-local dataset."""

import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from .config import ServiceError, required
from .conversion.launcher import run_onnx, run_rknn
from .edge_runtime import iter_samples
from .registry import uploaded_file
from .storage import now


class Tasks:
    def __init__(self, store, registry, deployments, dataset_root):
        self.store, self.registry, self.deps, self.dataset_root = (
            store,
            registry,
            deployments,
            dataset_root,
        )
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="zero-job")
        interrupted = store.all("SELECT * FROM jobs WHERE status IN ('queued','running')")
        for job in interrupted:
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
            except Exception as exc:
                message = str(exc) or type(exc).__name__
                status, level, error = "failed", "ERROR", message[:16000]
            finally:
                guard = self.deps.guard if cleanup else nullcontext()
                with guard:
                    if cleanup:
                        cleanup()
                    self.store.log(stage, level, message, model, job_id=key)
                    self._finish(key, status, result=result, error=error)

        try:
            self.pool.submit(work)
        except Exception as exc:
            self._finish(key, "failed", error=str(exc))
            if cleanup:
                cleanup()
            raise
        return self.store.job(key)

    def conversions(self, kind, form, files):
        key = uuid4().hex
        folder = self.store.jobs / key
        folder.mkdir()
        # Only generated names are passed to the isolated converter.
        try:
            model = {"name": form.get("name"), "version": form.get("version")}
            if kind == "onnx":
                source = required(form.get("source"), "model.py 代码", 512 * 1024)
                (folder / "model.py").write_text(source + "\n", encoding="utf-8")
                cfg = json.loads(form.get("config") or "{}")
                if not isinstance(cfg, dict):
                    raise ServiceError("模型配置需要一个 JSON 对象。")
                (folder / "config.json").write_text(
                    json.dumps(cfg, ensure_ascii=False), encoding="utf-8"
                )
                weights = uploaded_file(files, "weights")
                if not weights or Path(weights.filename).suffix.lower() not in (".pth", ".pt"):
                    raise ServiceError("请上传 .pth 或 .pt 格式的 state_dict 权重。")
                weights.save(folder / "weights.pth")
                if not (folder / "weights.pth").stat().st_size:
                    raise ServiceError("权重文件为空。")
                sample = uploaded_file(files, "sample")
                if sample:
                    if Path(sample.filename).suffix.lower() != ".npz":
                        raise ServiceError("示例输入应为按名称保存的 .npz 文件。")
                    sample.save(folder / "sample.npz")
                runner = run_onnx
            elif kind == "rknn":
                upload, first, mid = (
                    uploaded_file(files, "onnx"),
                    form.get("source_job"),
                    form.get("model_id"),
                )
                if sum(bool(x) for x in (upload, first, mid)) != 1:
                    raise ServiceError("请选择一个 ONNX 来源：文件、第一步任务或模型版本。")
                if upload:
                    if Path(upload.filename).suffix.lower() != ".onnx":
                        raise ServiceError("第二步需要 .onnx 文件。")
                    upload.save(folder / "input.onnx")
                elif first:
                    job = self.store.job(first)
                    if job["kind"] != "onnx" or job["status"] != "succeeded":
                        raise ServiceError("第一步尚无可用的 ONNX 产物。", 409)
                    shutil.copyfile(self.download(first), folder / "input.onnx")
                    model = {k: form.get(k) or job[k] for k in ("name", "version")}
                else:
                    with self.deps.guard:
                        model = self.registry.model(mid)
                        path, _ = self.registry.artifact(mid, "cpu")
                        shutil.copyfile(path, folder / "input.onnx")
                runner = run_rknn
            else:
                raise ServiceError("无此转换步骤。", 404)
            model["name"] = required(model["name"], "模型名称")
            model["version"] = required(model["version"], "版本", 64)
        except Exception:
            for file in folder.iterdir():
                file.unlink()
            folder.rmdir()
            raise

        def execute():
            runner(folder)
            output = folder / ("output." + kind)
            if not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError("转换器未生成有效文件。")
            return {"bytes": output.stat().st_size, "format": kind}

        return self._queue(key, kind, model, execute)

    def download(self, key):
        job = self.store.job(key)
        if not job["download_url"]:
            raise ServiceError("任务尚无可下载的转换文件。", 409)
        path = self.store.jobs / key / ("output." + job["kind"])
        if not path.is_file():
            raise ServiceError("转换产物文件不存在。", 404)
        return path

    def dataset(self, dep_id, path):
        path = required(path, "本机数据集路径", 4096)
        model = self.deps.acquire_batch(dep_id)
        key = uuid4().hex
        try:
            folder = self.store.jobs / key
            folder.mkdir()

            def execute():
                result = {"total": 0, "passed": 0, "failed": 0, "samples": [], "preview": None}
                start = perf_counter()
                with (folder / "samples.partial").open("w", encoding="utf-8") as report:
                    for sample in iter_samples(path, self.dataset_root):
                        result["total"] += 1
                        item = {"name": str(sample.relative_to(self.dataset_root))}
                        try:
                            data = self.deps.infer(dep_id, sample, model)
                            item["elapsed_ms"] = data["elapsed_ms"]
                            if result["preview"] is None:
                                result["preview"] = data
                            result["passed"] += 1
                        except Exception as exc:
                            item["error"] = str(exc)
                            result["failed"] += 1
                            self.store.log(
                                "dataset",
                                "ERROR",
                                item["name"] + " · " + str(exc),
                                model,
                                dep_id,
                                key,
                            )
                        report.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n")
                        if len(result["samples"]) < 100:
                            result["samples"].append(item)
                        if result["total"] == 1 or result["total"] % 10 == 0:
                            with self.store.connect(write=True) as db:
                                db.execute(
                                    "UPDATE jobs SET progress=? WHERE id=?", (result["total"], key)
                                )
                if not result["total"]:
                    raise ServiceError("数据集目录内没有 .npy 或 .npz 样本。")
                os.replace(folder / "samples.partial", folder / "samples.jsonl")
                result.update(
                    elapsed_ms=round((perf_counter() - start) * 1000, 3),
                    samples_truncated=result["total"] > 100,
                    report_url=f"/api/jobs/{key}/samples",
                )
                with self.store.connect(write=True) as db:
                    db.execute("UPDATE jobs SET progress=? WHERE id=?", (result["total"], key))
                return result

            return self._queue(
                key, "dataset", model, execute, lambda: self.deps.release_batch(dep_id)
            )
        except Exception:
            self.deps.release_batch(dep_id)
            raise
