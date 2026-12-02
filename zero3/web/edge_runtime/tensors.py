"""Tensor signatures, named NumPy inputs and bounded, lossless-value previews."""

from __future__ import annotations

import math
from collections.abc import Mapping

import numpy as np


def _dtype(value):
    try:
        dtype = np.dtype(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"无法识别张量类型 {value!r}") from exc
    if (
        value is None
        or dtype.kind not in "biufc"
        or dtype.itemsize > 16
        or dtype.kind == "f"
        and dtype.itemsize > 8
    ):
        raise ValueError(f"暂不支持张量类型 {value!r}，需要数值或布尔张量")
    return dtype


def validate_io(io: dict) -> dict:
    """Accept the public list format and the project's v1 name-keyed manifest."""
    if not isinstance(io, Mapping):
        raise ValueError("请提供包含 inputs 和 outputs 的张量声明")
    result = {}
    for group in ("inputs", "outputs"):
        ports = io.get(group)
        if isinstance(ports, Mapping):
            if not all(isinstance(item, Mapping) for item in ports.values()):
                raise ValueError(f"{group} 每个张量都需要名称、类型和形状")
            ports = [dict(item, name=name) for name, item in ports.items()]
        if not isinstance(ports, list) or (group == "outputs" and not ports):
            raise ValueError(f"{group} 需要张量声明列表，模型至少要有一个输出")
        names = set()
        result[group] = []
        for port in ports:
            if not isinstance(port, Mapping):
                raise ValueError(f"{group} 的张量声明需要是对象")
            name = port.get("name")
            if not isinstance(name, str) or not name.strip() or name in names:
                raise ValueError(f"{group} 含有缺失或重复的张量名 {name!r}")
            names.add(name)
            if "shape" not in port:
                raise ValueError(f"{name} 缺少 shape，标量用 []，未知维数用 null")
            shape = port["shape"]
            if shape is not None:
                if not isinstance(shape, (list, tuple)):
                    raise ValueError(f"{name}.shape 应是维度数组或 null")
                for dim in shape:
                    if dim is None or (isinstance(dim, str) and dim.strip()):
                        continue
                    if type(dim) is not int or dim < -1:
                        raise ValueError(f"{name} 含无效维度 {dim!r}")
                shape = [None if dim == -1 else dim for dim in shape]
            item = {"name": name, "dtype": _dtype(port.get("dtype")).name, "shape": shape}
            if group == "inputs" and "layout" in port:
                layout = str(port["layout"]).lower()
                if layout not in {"nchw", "nhwc"}:
                    raise ValueError(f"{name}.layout 应为 nchw 或 nhwc")
                item["layout"] = layout
            result[group].append(item)
    return result


def bind_tensors(values: Mapping, ports: list, symbols=None) -> dict[str, np.ndarray]:
    """Bind by name, including shared dynamic axes and scalar shape []."""
    if not isinstance(values, Mapping):
        raise ValueError("张量需要按名称传入")
    wanted = [item["name"] for item in ports]
    if values.keys() != set(wanted):
        missing = [name for name in wanted if name not in values]
        extra = [name for name in values if name not in wanted]
        raise ValueError(f"张量名称不匹配，缺少 {missing}，多出 {extra}")
    if symbols is None:
        symbols = {}
    bound = {}
    for item in ports:
        name = item["name"]
        array = values[name]
        if not isinstance(array, np.ndarray):
            raise ValueError(f"{name} 需要 NumPy 数组")
        dtype, shape = item["dtype"], item["shape"]
        if array.dtype.name != dtype:
            raise ValueError(f"{name} 期望 {dtype}，实际 {array.dtype.name}")
        if shape is not None:
            if len(shape) != array.ndim:
                raise ValueError(f"{name} 期望形状 {shape}，实际 {list(array.shape)}")
            for index, (dim, actual) in enumerate(zip(shape, array.shape)):
                symbolic = isinstance(dim, str)
                required = symbols.setdefault(dim, actual) if symbolic else dim
                if required is not None and actual != required:
                    expected = f"{dim}={required}" if symbolic else str(required)
                    raise ValueError(f"{name} 第 {index} 轴期望 {expected}，实际 {actual}")
        normalized = array.astype(np.dtype(dtype), copy=False)
        bound[name] = (
            normalized if normalized.flags.c_contiguous else np.ascontiguousarray(normalized)
        )
    return bound


def _json_scalar(value):
    if isinstance(value, complex):
        return [_json_scalar(value.real), _json_scalar(value.imag)]
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"
    if isinstance(value, int) and abs(value) > (1 << 53) - 1:
        return str(value)  # Preserve integers outside JavaScript's exact range.
    return value


def preview(tensors: Mapping[str, np.ndarray], limit: int = 512) -> list[dict]:
    """C-order prefix, without model-specific normalization or postprocessing."""
    if limit < 1:
        raise ValueError("预览长度必须大于零")
    output = []
    for name, array in tensors.items():
        _dtype(array.dtype)
        raw = array.flat[:limit].tolist()
        output.append(
            {
                "name": name,
                "dtype": array.dtype.name,
                "shape": list(array.shape),
                "total": int(array.size),
                "values": [_json_scalar(value) for value in raw],
            }
        )
    return output
