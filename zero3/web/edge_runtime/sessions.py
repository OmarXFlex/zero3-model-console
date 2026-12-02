"""Local CPU/NPU session ownership, signatures and explicit backend selection."""

from __future__ import annotations

import os
import platform
import threading
from contextlib import suppress
from importlib.util import find_spec
from pathlib import Path
from typing import BinaryIO

from .tensors import bind_tensors, validate_io


def _reject_external_tensors(model):
    # Includes sparse initializers, function attributes and tensors inside subgraphs.
    stack = [model]
    while stack:
        message = stack.pop()
        if message.DESCRIPTOR.full_name == "onnx.TensorProto" and (
            message.external_data or message.data_location == message.EXTERNAL
        ):
            raise ValueError("模型引用外部权重。请将权重合并到一个 ONNX 文件后再上传")
        for descriptor, value in message.ListFields():
            if descriptor.message_type is None:
                continue
            repeated = getattr(descriptor, "is_repeated", None)
            if repeated is None:
                repeated = descriptor.label == descriptor.LABEL_REPEATED
            if repeated:
                stack.extend(value)
            else:
                stack.append(value)


def inspect_onnx(source: Path | BinaryIO) -> dict:
    try:
        import onnx
    except (ImportError, OSError) as exc:
        raise RuntimeError("ONNX 检查需要安装 onnx") from exc
    try:
        if hasattr(source, "read"):
            model = onnx.load_model_from_string(source.read())
        else:
            model = onnx.load_model(source, load_external_data=False)
        _reject_external_tensors(model)
        onnx.checker.check_model(model)
        graph = model.graph
        initializers = {t.name for t in graph.initializer}
        initializers.update(t.values.name for t in graph.sparse_initializer)

        def tensor_spec(info):
            if not info.type.HasField("tensor_type"):
                raise ValueError(f"ONNX 图中的 {info.name} 需要是数值或布尔张量")
            tensor = info.type.tensor_type
            dtype = onnx.helper.tensor_dtype_to_np_dtype(tensor.elem_type)
            shape = None
            if tensor.HasField("shape"):
                shape = []
                for dimension in tensor.shape.dim:
                    member = dimension.WhichOneof("value")
                    shape.append(getattr(dimension, member) if member else None)
            return {"name": info.name, "dtype": str(dtype), "shape": shape}

        return validate_io(
            {
                "inputs": [tensor_spec(v) for v in graph.input if v.name not in initializers],
                "outputs": [tensor_spec(v) for v in graph.output],
            }
        )
    except (FileNotFoundError, ValueError):
        raise
    except Exception as exc:
        raise ValueError(f"ONNX 结构校验失败：{exc}") from exc


def _rknpu_device_present():
    if platform.system() != "Linux" or platform.machine().lower() not in {"aarch64", "arm64"}:
        return False
    for path in (
        Path("/proc/device-tree/compatible"),
        Path("/sys/firmware/devicetree/base/compatible"),
    ):
        if path.is_file():
            try:
                if b"rk3566" not in path.read_bytes().lower():
                    return False
                break
            except OSError:
                continue
    if os.access("/dev/rknpu", os.R_OK | os.W_OK):
        return True
    for render in Path("/sys/class/drm").glob("renderD*"):
        driver = (render / "device" / "driver").resolve()
        if driver.name.startswith("rknpu") and os.access(
            f"/dev/dri/{render.name}", os.R_OK | os.W_OK
        ):
            return True
    return False


def available_backends() -> list[str]:
    available = []
    if find_spec("onnx") and find_spec("onnxruntime"):
        try:
            import onnxruntime as ort

            if "CPUExecutionProvider" in ort.get_available_providers():
                available.append("cpu")
        except (ImportError, OSError):
            pass
    if _rknpu_device_present() and find_spec("rknnlite"):
        try:
            from rknnlite.api import RKNNLite  # noqa: F401

            available.append("npu")
        except (ImportError, OSError):
            pass
    return available


class _Session:
    def __init__(self, io, handle):
        self.io = io
        self._handle = handle
        self._lock = threading.Lock()

    def run(self, tensors):
        with self._lock:
            if self._handle is None:
                raise RuntimeError("模型会话已停止")
            symbols = {}
            inputs = bind_tensors(tensors, self.io["inputs"], symbols)
            names = [p["name"] for p in self.io["outputs"]]
            values = self._infer(inputs, names)
            if not isinstance(values, (list, tuple)) or len(values) != len(names):
                raise RuntimeError("运行时返回的输出数量与模型声明不符")
            return bind_tensors(dict(zip(names, values)), self.io["outputs"], symbols)

    def close(self):
        with self._lock:
            if self._handle is not None:
                try:
                    self._release()
                finally:
                    self._handle = None

    def _release(self):
        # ORT releases its native session when the owning Python reference is dropped.
        pass


class _CpuSession(_Session):
    def __init__(self, path):
        io = inspect_onnx(path)
        try:
            import onnxruntime as ort
        except (ImportError, OSError) as exc:
            raise RuntimeError("CPU 推理需要安装可用的 onnxruntime") from exc
        options = ort.SessionOptions()
        threads = int(os.environ.get("ZERO3_ORT_THREADS", "1"))
        if threads < 1:
            raise ValueError("ZERO3_ORT_THREADS 应为正整数")
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        handle = ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        super().__init__(io, handle)

    def _infer(self, inputs, names):
        return self._handle.run(names, inputs)


class _NpuSession(_Session):
    def __init__(self, path, io):
        io = validate_io(io)
        if not _rknpu_device_present():
            raise RuntimeError("未找到可访问的 RK3566 RKNPU 设备，请检查板卡、驱动与设备权限")
        try:
            from rknnlite.api import RKNNLite
        except (ImportError, OSError) as exc:
            raise RuntimeError("NPU 推理需要板端匹配的 RKNN-Toolkit-Lite2") from exc
        handle = RKNNLite()
        try:
            status = handle.load_rknn(str(path))
            if status != 0:
                raise RuntimeError(f"加载 RKNN 模型失败，返回码 {status}")
            status = handle.init_runtime()  # Local RK3566 is single-core; no core mask.
            if status != 0:
                raise RuntimeError(f"初始化 RKNPU 失败，返回码 {status}，请检查编译目标及驱动版本")
        except Exception:
            with suppress(Exception):
                handle.release()
            raise
        super().__init__(io, handle)

    def _infer(self, inputs, names):
        arrays = list(
            inputs.values()
        )  # bind_tensors orders inputs by the compiled model's declaration.
        formats = [
            p.get("layout", "nchw" if a.ndim == 4 else "nhwc")
            for p, a in zip(self.io["inputs"], arrays)
        ]
        return self._handle.inference(inputs=arrays, data_format=formats)

    def _release(self):
        self._handle.release()


def open_session(path: Path, backend: str, io: dict | None = None):
    if backend == "cpu":
        return _CpuSession(Path(path))
    if backend == "npu":
        return _NpuSession(Path(path), io)
    raise ValueError(f"未知推理后端 {backend!r}")
