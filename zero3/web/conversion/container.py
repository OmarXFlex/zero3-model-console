"""Execute a short-lived conversion container with resource limits and bounded logs."""

import csv
import io
import os
import re
import subprocess
import threading
import uuid
from contextlib import suppress
from pathlib import Path

from ..job_capacity import CONTAINER_FILE_LIMIT


class ConversionError(RuntimeError):
    """A configuration, worker or artifact failure suitable for the job log."""


def bind_mount(source, target, readonly=False):
    fields = ["type=bind", "source=" + str(source), "target=" + target]
    if readonly:
        fields.append("readonly")
    stream = io.StringIO()
    csv.writer(stream, lineterminator="\n").writerow(fields)
    return stream.getvalue().rstrip("\n")


def _memory_limit_mib():
    """Leave space for the management service, inference sessions and the kernel."""
    configured = os.getenv("ZERO_WEB_CONVERSION_MEMORY_MIB")
    if configured is not None:
        try:
            limit = int(configured)
        except ValueError:
            limit = 0
        if limit < 6:
            raise ConversionError("ZERO_WEB_CONVERSION_MEMORY_MIB 需要至少 6 MiB 的整数。")
        return limit

    available = []
    try:
        meminfo = Path("/proc/meminfo").read_text(encoding="ascii")
        match = re.search(r"^MemAvailable:\s+(\d+)\s+kB", meminfo, re.MULTILINE)
        if match:
            available.append(int(match[1]) * 1024)
    except OSError:
        pass
    # Under systemd or in a management container, physical memory can exceed
    # the process's actual cgroup ceiling. The Docker daemon is local.
    paths = (
        ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory.current"),
        (
            "/sys/fs/cgroup/memory/memory.limit_in_bytes",
            "/sys/fs/cgroup/memory/memory.usage_in_bytes",
        ),
    )
    for maximum, current in paths:
        try:
            ceiling = int(Path(maximum).read_text(encoding="ascii"))
            usage = int(Path(current).read_text(encoding="ascii"))
            available.append(max(0, ceiling - usage))
        except (OSError, ValueError):
            continue  # cgroup v2 uses "max" for an unlimited ceiling.
    if not available:
        return 2048
    return max(6, min(4096, min(available) * 7 // (10 * 1024**2)))


def _invoke(command, docker, name, timeout):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    tail = bytearray()
    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
    except OSError as exc:
        raise ConversionError(f"无法启动 Docker 客户端：{exc}") from exc

    def drain():
        with proc.stdout as output:
            while chunk := output.read(8192):
                tail.extend(chunk)
                del tail[:-12288]

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    try:
        status = proc.wait(timeout=timeout + 20)
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
        proc.kill()
        proc.wait()
        # The container also has an independent in-container timeout.
        with suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(
                [docker, "rm", "--force", name],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=flags,
                check=False,
            )
        if isinstance(exc, KeyboardInterrupt):
            raise
        raise ConversionError(f"转换超时（{timeout} 秒）。") from exc
    finally:
        reader.join(timeout=4)
    detail = re.sub(r"\x1b\[[0-9;]*m", "", tail.decode("utf-8", errors="replace")).strip()
    if status == 124:
        raise ConversionError(f"转换超时（{timeout} 秒）。\n{detail}")
    if status == 137:
        raise ConversionError(
            f"转换容器被强制终止（137）。请核对内存余量、容器内存上限和转换超时。\n{detail}"
        )
    if status == 153:
        raise ConversionError("转换文件超过单任务输出上限，请核对模型大小和 ZERO_WEB_OUTPUT_MIN_MIB。")
    if status:
        raise ConversionError(
            f"转换容器退出，状态 {status}。\n{detail or '请检查 Docker 引擎和转换镜像。'}"
        )


def run_container(docker, image, stage, timeout, python_args, mounts=(), *, file_limit=CONTAINER_FILE_LIMIT):
    memory_mib = _memory_limit_mib()
    cpus = min(2, os.cpu_count() or 1)
    name = "zero3-convert-" + uuid.uuid4().hex
    command = [
        docker,
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--user",
        "65534:65534",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges=true",
        "--pids-limit",
        "192",
        "--cpus",
        str(cpus),
        "--memory",
        f"{memory_mib}m",
        "--memory-swap",
        f"{memory_mib}m",
        "--ulimit",
        f"fsize={file_limit}:{file_limit}",
        "--log-driver",
        "none",
        "--tmpfs",
        f"/tmp:rw,nosuid,nodev,mode=1777,size={memory_mib // 2}m",
        "--workdir",
        "/tmp",
        "--env",
        "HOME=/tmp",
        "--env",
        f"OMP_NUM_THREADS={cpus}",
        "--env",
        f"OPENBLAS_NUM_THREADS={cpus}",
    ]
    for mount in mounts:
        command.extend(["--mount", mount])
    command.extend(
        [
            "--entrypoint",
            "/usr/bin/timeout",
            image,
            "--kill-after=10s",
            str(timeout),
            "/bin/sh",
            "-c",
            'exec "${ZERO3_ONNX_PYTHON:-python3}" -IBu "$@"' if stage == "onnx"
            else 'exec "${ZERO3_RKNN_PYTHON:-python3}" -IBu "$@"',
            "worker",
            *python_args,
        ]
    )
    _invoke(command, docker, name, timeout)
