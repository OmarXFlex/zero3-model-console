"""Run submitted model code only inside a disposable, offline Linux container."""

import csv
import io
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import uuid
from pathlib import Path

_CONVERSION_SLOT = threading.Lock()


class ConversionError(RuntimeError):
    """A configuration, worker or artifact failure suitable for the job log."""


def converter_environment():
    return {
        "docker_cli": shutil.which("docker") is not None,
        "images": {
            stage: os.getenv(f"ZERO_WEB_{stage.upper()}_IMAGE", f"zero3-web-{stage}:1")
            for stage in ("onnx", "rknn")
        },
    }


def _bind(source, target, readonly=False):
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
        ("/sys/fs/cgroup/memory/memory.limit_in_bytes", "/sys/fs/cgroup/memory/memory.usage_in_bytes"),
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
        try:
            subprocess.run(
                [docker, "rm", "--force", name],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                creationflags=flags,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass  # The container's own timeout remains active.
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
    if status:
        raise ConversionError(
            f"转换容器退出，状态 {status}。\n{detail or '请检查 Docker 引擎和转换镜像。'}"
        )


def _run(job_dir, stage):
    docker = shutil.which("docker")
    if not docker:
        raise ConversionError(
            "转换服务需要 Docker Linux 容器。请在服务主机安装 Docker 并构建转换镜像。"
        )
    image = converter_environment()["images"][stage]
    try:
        timeout = int(os.getenv("ZERO_WEB_CONVERSION_TIMEOUT", "900"))
    except ValueError as exc:
        raise ConversionError("ZERO_WEB_CONVERSION_TIMEOUT 需要正整数秒。") from exc
    if timeout < 1:
        raise ConversionError("ZERO_WEB_CONVERSION_TIMEOUT 需要正整数秒。")
    job_dir = Path(job_dir).resolve(strict=True)
    names = ["model.py", "weights.pth", "config.json"] if stage == "onnx" else ["input.onnx"]
    if stage == "onnx" and (job_dir / "sample.npz").exists():
        names.append("sample.npz")
    out_name = "output." + stage
    with _CONVERSION_SLOT, tempfile.TemporaryDirectory(dir=job_dir, prefix=".worker-") as tmp:
        memory_mib = _memory_limit_mib()
        cpus = min(2, os.cpu_count() or 1)
        scratch = Path(tmp)
        inputs = scratch / "inputs"
        inputs.mkdir(mode=0o755)
        inputs.chmod(0o755)
        for filename in names:
            original = job_dir / filename
            if original.is_symlink() or not original.is_file():
                raise ConversionError(f"转换任务缺少输入文件 {filename}。")
            dest = inputs / filename
            shutil.copyfile(original, dest)
            dest.chmod(0o444)
        result = scratch / out_name
        result.touch()
        result.chmod(0o666)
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
            "fsize=2147483647:2147483647",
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
            "--mount",
            _bind(inputs, "/inputs", readonly=True),
            # Only this one pre-created file is writable on the host.
            "--mount",
            _bind(result, "/output/" + out_name),
        ]
        command.extend(
            [
                "--entrypoint",
                "/usr/bin/timeout",
                image,
                "--kill-after=10s",
                str(timeout),
                "python3",
                "-IBu",
                "/opt/worker.py",
                stage,
            ]
        )
        _invoke(command, docker, name, timeout)
        info = result.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
            raise ConversionError(f"转换器没有生成有效的 {out_name}。")
        result.chmod(0o600)
        final = job_dir / out_name
        result.replace(final)
        return final


def run_onnx(job_dir: Path) -> Path:
    return _run(job_dir, "onnx")


def run_rknn(job_dir: Path) -> Path:
    return _run(job_dir, "rknn")
