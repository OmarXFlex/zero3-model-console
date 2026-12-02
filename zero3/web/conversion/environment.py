"""Resolve conversion image names and probe the local Docker engine without running jobs."""

import os
import shutil
import subprocess
import threading
import time
from copy import deepcopy
from typing import NamedTuple

_ENVIRONMENT_LOCK = threading.Lock()
_ENVIRONMENT_TTL = 10
_PROBE_TIMEOUT = 3
_environment_cache = None

DEFAULT_IMAGE = "zero3-web-rknn:2"


def image_name(stage):
    return os.getenv(f"ZERO_WEB_{stage.upper()}_IMAGE") or os.getenv("ZERO_WEB_CONVERTER_IMAGE") or DEFAULT_IMAGE


class _Probe(NamedTuple):
    code: str
    reason: str
    platform: str = ""


def _probe_platform(docker, image=None):
    if image:
        args = ["image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", "--", image]
        subject = f"转换镜像 {image}"
    else:
        args = ["version", "--format", "{{.Server.Os}}/{{.Server.Arch}}"]
        subject = "Docker 引擎"
    try:
        process = subprocess.run(
            [docker, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_PROBE_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _Probe("timeout", f"查询{subject}超时。请检查 Docker 服务后重试。")
    except PermissionError:
        return _Probe("permission_denied", "管理服务账号没有执行 Docker 客户端的权限。")
    except OSError:
        return _Probe("daemon_unreachable", "无法启动 Docker 客户端，请检查管理服务主机上的安装。")
    if process.returncode == 0 and process.stdout.strip():
        platform = process.stdout.strip().lower()
        return _Probe("ready", f"{subject}已就绪（{platform}）。", platform)
    error = process.stderr.lower()
    if any(
        hint in error
        for hint in ("permission denied", "access is denied", "access denied", "forbidden")
    ):
        return _Probe(
            "permission_denied",
            f"管理服务账号没有访问{subject}的权限。请检查 Docker 访问权限并重启管理服务。",
        )
    if image:
        if "no such image" in error or "no such object" in error or "not found" in error:
            return _Probe("image_missing", f"本机缺少转换镜像 {image}。请构建镜像或运行完整安装。")
        return _Probe(
            "image_error", f"无法读取本机转换镜像 {image}。请检查镜像标签和 Docker 服务。"
        )
    return _Probe(
        "daemon_unreachable", "管理服务连接不到 Docker 引擎。请启动 Docker 并检查连接设置。"
    )


def _environment(docker, images):
    engine = (
        _probe_platform(docker)
        if docker
        else _Probe("cli_missing", "管理服务主机没有 Docker 客户端。请运行完整安装或安装 Docker。")
    )
    daemon = bool(engine.platform)
    if daemon and engine.platform not in ("linux/amd64", "linux/arm64"):
        engine = _Probe(
            "unsupported_engine",
            f"已连接 {engine.platform} 引擎。转换需要 Linux 的 amd64 或 arm64 引擎。",
        )
    platforms = (
        {image: _probe_platform(docker, image) for image in dict.fromkeys(images.values())}
        if engine.code == "ready" else {}
    )
    stages = {}
    for stage, image in images.items():
        status = engine
        if engine.code == "ready":
            status = platforms[image]
            if status.platform and status.platform != engine.platform:
                status = _Probe(
                    "image_incompatible",
                    f"镜像 {image} 的平台是 {status.platform}。请为本机 {engine.platform} 重新构建。",
                )
        stages[stage] = {
            "image": image,
            "ready": status.code == "ready",
            "code": status.code,
            "reason": status.reason,
        }
    return {
        "docker_cli": bool(docker),
        "docker_daemon": daemon,
        "docker_reason": engine.reason,
        "images": images,
        "stages": stages,
    }


def converter_environment():
    """Probe the manager's Docker access and native images, sharing a short-lived snapshot."""
    global _environment_cache
    docker = shutil.which("docker")
    images = {stage: image_name(stage) for stage in ("onnx", "rknn")}
    key = (docker, tuple(images.values()), os.getenv("DOCKER_CONTEXT"), os.getenv("DOCKER_HOST"))
    with _ENVIRONMENT_LOCK:
        if _environment_cache:
            cached_key, expires, snapshot = _environment_cache
            if key == cached_key and time.monotonic() < expires:
                return deepcopy(snapshot)
        snapshot = _environment(docker, images)
        _environment_cache = key, time.monotonic() + _ENVIRONMENT_TTL, snapshot
        return deepcopy(snapshot)
