"""Resolve conversion inputs against the registry and prior jobs; own downloaded artifacts."""

import json
import shutil
from contextlib import contextmanager
from pathlib import Path

from ..config import ServiceError, required
from ..job_capacity import FORM_SPACE, MIB
from ..uploads import uploaded_file
from .launcher import run_onnx, run_rknn


def save_upload(upload, path, budget):
    written = 0
    with path.open("xb") as target:
        while chunk := upload.stream.read(min(MIB, budget - written + 1)):
            if written + len(chunk) > budget:
                raise ServiceError("上传文件超过本次预约大小，请重新选择并提交。", 413)
            target.write(chunk)
            written += len(chunk)
    return written


def stage_export(folder, form, files, budget):
    source = required(form.get("source"), "model.py 代码", 512 * 1024)
    cfg = json.loads(form.get("config") or "{}")
    if not isinstance(cfg, dict):
        raise ServiceError("模型配置需要一个 JSON 对象。")
    config = json.dumps(cfg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    code = (source + "\n").encode("utf-8")
    if len(config) + len(code) > FORM_SPACE:
        raise ServiceError("模型代码与构造参数过大。", 413)
    (folder / "model.py").write_bytes(code)
    (folder / "config.json").write_bytes(config)
    weights = uploaded_file(files, "weights")
    if not weights or Path(weights.filename).suffix.lower() not in (".pth", ".pt"):
        raise ServiceError("请上传 .pth 或 .pt 格式的 state_dict 权重。")
    used = save_upload(weights, folder / "weights.pth", budget)
    if not used:
        raise ServiceError("权重文件为空。")
    sample = uploaded_file(files, "sample")
    if sample:
        if Path(sample.filename).suffix.lower() != ".npz":
            raise ServiceError("示例输入应为按名称保存的 .npz 文件。")
        save_upload(sample, folder / "sample.npz", budget - used)


class ConversionJobs:
    def __init__(self, store, registry, registry_guard, artifacts):
        self.store, self.artifacts = store, artifacts
        self.registry = registry
        self.registry_guard = registry_guard

    @contextmanager
    def reference(self, first, mid):
        if first and mid:
            raise ServiceError("请选择一个 ONNX 来源。")
        if first:
            with self.artifacts.borrow(first, kinds=("onnx",)) as path:
                yield path, self.store.job(first)
        elif mid:
            with self.registry_guard:
                model = self.registry.model(mid)
                path, _ = self.registry.artifact(mid, "cpu")
                yield path, model
        else:
            yield None, {}

    def prepare(self, folder, kind, form, files, budget, reference, source_model):
        model = {"name": form.get("name"), "version": form.get("version")}
        if kind == "onnx":
            stage_export(folder, form, files, budget)
            runner = run_onnx
        elif kind == "rknn":
            upload = uploaded_file(files, "onnx")
            if bool(upload) == bool(reference):
                raise ServiceError("请选择一个 ONNX 来源：文件、第一步任务或模型版本。")
            if reference:
                shutil.copyfile(reference, folder / "input.onnx")
                if form.get("model_id"):
                    model = source_model
                else:
                    model = {k: form.get(k) or source_model[k] for k in ("name", "version")}
            else:
                if Path(upload.filename).suffix.lower() != ".onnx":
                    raise ServiceError("第二步需要 .onnx 文件。")
                save_upload(upload, folder / "input.onnx", budget)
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
