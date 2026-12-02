"""Numeric NPY/NPZ readers and discovery beneath an operator-selected dataset root."""

from __future__ import annotations

import math
import os
import stat
import zipfile
from contextlib import ExitStack
from pathlib import Path

import numpy as np

from .tensors import bind_tensors, validate_io


def _read_npy(stream, file_size: int, budget: int) -> np.ndarray:
    version = np.lib.format.read_magic(stream)
    if version == (1, 0):
        reader = np.lib.format.read_array_header_1_0
        length_size = 2
    elif version in {(2, 0), (3, 0)}:
        # Numeric scalar dtypes use the same ASCII header fields in v2/v3.
        reader = np.lib.format.read_array_header_2_0
        length_size = 4
    else:
        raise ValueError(f"不支持的 NPY 版本 {version}")
    header_offset = stream.tell()
    raw_length = stream.read(length_size)
    header_length = int.from_bytes(raw_length, "little")
    if (
        len(raw_length) != length_size
        or header_length > 65536
        or header_length > file_size - stream.tell()
    ):
        raise ValueError("NPY 文件头长度无效")
    stream.seek(header_offset)
    shape, fortran_order, dtype = reader(stream, max_header_size=65536)
    if dtype.hasobject or dtype.kind not in "biufc":
        raise ValueError("输入文件需要数值或布尔张量，禁止加载对象或 pickle")
    if any(n < 0 for n in shape):
        raise ValueError("NPY 文件的实际形状不能包含负数")
    expected = math.prod(shape) * dtype.itemsize
    if expected > budget:
        raise ValueError("单个样本超过解码大小限制，可在服务端配置 ZERO3_SAMPLE_MAX_MIB")
    if expected != file_size - stream.tell():
        raise ValueError("NPY 声明的形状与数据长度不一致，每个 NPY 文件应包含一个张量")
    data = stream.read(expected)
    if len(data) != expected:
        raise ValueError("NPY 张量数据不完整")
    return np.frombuffer(data, dtype=dtype).reshape(shape, order="F" if fortran_order else "C")


def load_sample(path, io: dict) -> dict[str, np.ndarray]:
    """Load one file path or seekable upload stream; preserve names, axes and dtypes."""
    ports = validate_io(io)["inputs"]
    names = [p["name"] for p in ports]
    budget = int(os.environ.get("ZERO3_SAMPLE_MAX_MIB", "128")) * 1024**2
    if budget < 1:
        raise ValueError("ZERO3_SAMPLE_MAX_MIB 应为正整数")
    try:
        with ExitStack() as files:
            stream = path if hasattr(path, "read") else files.enter_context(Path(path).open("rb"))
            file_size = stream.seek(0, os.SEEK_END)
            stream.seek(0)
            prefix = stream.read(6)
            stream.seek(0)
            if prefix == b"\x93NUMPY":
                if len(names) != 1:
                    raise ValueError(f"该模型含 {len(names)} 个输入，请使用命名 NPZ：{names}")
                values = {names[0]: _read_npy(stream, file_size, budget)}
            elif prefix.startswith(b"PK"):
                values = {}
                with zipfile.ZipFile(stream) as bundle:
                    members = [entry for entry in bundle.infolist() if not entry.is_dir()]
                    keys = [entry.filename[:-4] for entry in members]
                    if any(not entry.filename.endswith(".npy") for entry in members):
                        raise ValueError("NPZ 应仅包含命名的 .npy 张量")
                    if len(set(keys)) != len(keys):
                        raise ValueError("NPZ 中含重复张量名")
                    if set(keys) != set(names):
                        raise ValueError(f"NPZ 的输入名应为 {names}，实际 {keys}")
                    for key, entry in zip(keys, members):
                        with bundle.open(entry) as member:
                            values[key] = _read_npy(member, entry.file_size, budget)
                        budget -= values[key].nbytes
            else:
                raise ValueError("输入需要 NPY 文件，或一个样本对应的命名 NPZ 文件")
        return bind_tensors(values, ports)
    except (EOFError, zipfile.BadZipFile) as exc:
        raise ValueError(f"样本文件不完整或已损坏：{exc}") from exc


def _require_inside(candidate: Path, root: Path) -> Path:
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(root):
        raise ValueError("数据集路径超出配置的本地数据集根目录")
    return resolved


def _is_directory_link(path: Path) -> bool:
    status = path.lstat()
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _walk_error(error):
    raise error


def iter_samples(path, root):
    """Yield resolved regular NPY/NPZ paths in deterministic, recursive order."""
    if not str(path).strip():
        raise ValueError("请输入数据集文件或目录路径")
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError("配置的数据集根路径需要是目录")
    requested = Path(path)
    if requested.anchor and not requested.is_relative_to(root):
        raise ValueError("绝对数据集路径须位于配置的数据集根目录内")
    target = _require_inside(root / requested, root)
    suffixes = {".npy", ".npz"}
    if not target.is_dir():
        if not target.is_file() or target.suffix.lower() not in suffixes:
            raise ValueError("数据集应为 .npy、.npz 文件或包含这些文件的目录")
        yield target
        return
    found = False
    for current, directories, filenames in os.walk(target, onerror=_walk_error, followlinks=False):
        current = _require_inside(Path(current), root)
        directories[:] = sorted(d for d in directories if not _is_directory_link(current / d))
        for filename in sorted(filenames):
            candidate = current / filename
            if candidate.suffix.lower() in suffixes:
                sample = _require_inside(candidate, root)
                if not sample.is_file():
                    raise ValueError(f"样本应为常规文件：{filename}")
                found = True
                yield sample
    if not found:
        raise ValueError("目录中没有 .npy 或 .npz 样本")
