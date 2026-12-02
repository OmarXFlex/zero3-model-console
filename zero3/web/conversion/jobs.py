"""Resolve conversion inputs against the registry and prior jobs; own downloaded artifacts."""

import json
import shutil
from pathlib import Path

from ..config import ServiceError, required
from ..uploads import uploaded_file
from .launcher import run_onnx, run_rknn


def stage_export(folder, form, files):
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


class ConversionJobs:
    def __init__(self, store, registry, registry_guard):
        self.store = store
        self.registry = registry
        self.registry_guard = registry_guard

    def prepare(self, folder, kind, form, files):
        model = {"name": form.get("name"), "version": form.get("version")}
        if kind == "onnx":
            stage_export(folder, form, files)
            runner = run_onnx
        elif kind == "rknn":
            model = self._stage_compile(folder, form, files, model)
            runner = run_rknn
        else:
            raise ServiceError("无此转换步骤。", 404)
        model["name"] = required(model["name"], "模型名称")
        model["version"] = required(model["version"], "版本", 64)

        def execute():
            runner(folder)
            output = folder / ("output." + kind)
            if not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError("转换器未生成有效文件。")
            return {"bytes": output.stat().st_size, "format": kind}

        return model, execute

    def _stage_compile(self, folder, form, files, model):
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
            with self.registry_guard:
                model = self.registry.model(mid)
                path, _ = self.registry.artifact(mid, "cpu")
                shutil.copyfile(path, folder / "input.onnx")
        return model

    def download(self, key):
        job = self.store.job(key)
        if not job["download_url"]:
            raise ServiceError("任务尚无可下载的转换文件。", 409)
        path = self.store.jobs / key / ("output." + job["kind"])
        if not path.is_file():
            raise ServiceError("转换产物文件不存在。", 404)
        return path
