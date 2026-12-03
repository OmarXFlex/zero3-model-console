"""Prepare isolated inputs and publish verified conversion artifacts."""

import os
import shutil
import stat
import tempfile
import threading
from pathlib import Path

from ..job_capacity import output_limit
from .container import ConversionError, bind_mount, run_container
from .environment import converter_environment as converter_environment
from .environment import image_name

_CONVERSION_SLOT = threading.Lock()


def conversion_timeout():
    try:
        timeout = int(os.getenv("ZERO_WEB_CONVERSION_TIMEOUT", "900"))
    except ValueError as exc:
        raise ConversionError("ZERO_WEB_CONVERSION_TIMEOUT 需要正整数秒。") from exc
    if timeout < 1:
        raise ConversionError("ZERO_WEB_CONVERSION_TIMEOUT 需要正整数秒。")
    return timeout


def verify_worker_access(stage):
    """Start the installed worker with the service account and production isolation."""
    checks = {
        "onnx": (
            "import torch, onnx, onnxruntime as ort\n"
            "assert 'CPUExecutionProvider' in ort.get_available_providers()\n"
        ),
        "rknn": (
            "from rknn.api import RKNN\n"
            "sdk = RKNN()\n"
            "try:\n"
            "    assert sdk.config(target_platform='rk3566') in (0, None)\n"
            "finally:\n"
            "    sdk.release()\n"
        ),
    }
    docker = shutil.which("docker")
    if not docker:
        raise ConversionError("管理服务主机缺少 Docker 客户端。")
    probe = "import runpy\nrunpy.run_path('/opt/worker.py')\n" + checks[stage]
    run_container(docker, image_name(stage), stage, 120, ["-c", probe])


def verify_pipeline():
    """Use the same sandbox as a user job, with the bundled deterministic fixture."""
    docker = shutil.which("docker")
    if not docker:
        raise ConversionError("管理服务主机缺少 Docker 客户端。")
    run_container(docker, image_name("onnx"), "onnx", conversion_timeout(), ["/opt/check_image.py"])


def _run(job_dir, stage):
    docker = shutil.which("docker")
    if not docker:
        raise ConversionError(
            "转换服务需要 Docker Linux 容器。请在服务主机安装 Docker 并构建转换镜像。"
        )
    image = image_name(stage)
    timeout = conversion_timeout()
    job_dir = Path(job_dir).resolve(strict=True)
    names = ["model.py", "weights.pth", "config.json"] if stage == "onnx" else ["input.onnx"]
    if stage == "onnx" and (job_dir / "sample.npz").exists():
        names.append("sample.npz")
    out_name = "output." + stage
    with _CONVERSION_SLOT, tempfile.TemporaryDirectory(dir=job_dir, prefix=".worker-") as tmp:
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
        # Only this one pre-created file is writable on the host.
        mounts = [bind_mount(inputs, "/inputs", readonly=True), bind_mount(result, "/output/" + out_name)]
        limit = output_limit(sum((inputs / name).stat().st_size for name in names))
        run_container(docker, image, stage, timeout, ["/opt/worker.py", stage], mounts, file_limit=limit)
        info = result.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
            raise ConversionError(f"转换器没有生成有效的 {out_name}。")
        if info.st_size > limit:
            raise ConversionError("转换文件超过已预留的输出空间。")
        result.chmod(0o600)
        final = job_dir / out_name
        result.replace(final)
        return final


def run_onnx(job_dir: Path) -> Path:
    return _run(job_dir, "onnx")


def run_rknn(job_dir: Path) -> Path:
    return _run(job_dir, "rknn")
