"""Configuration shared by the local manager and the optional board agent."""

import os
from dataclasses import dataclass
from pathlib import Path


class ServiceError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Settings:
    directory: Path
    dataset_root: Path
    agent_url: str = ""
    agent_token: str = ""
    password: str = ""

    @classmethod
    def load(cls, directory=None, dataset_root=None):
        return cls(
            Path(directory or os.getenv("ZERO_WEB_HOME", ".zero-web")).expanduser().resolve(),
            Path(dataset_root or os.getenv("ZERO_DATASET_ROOT", ".")).expanduser().resolve(),
            os.getenv("ZERO_AGENT_URL", "").rstrip("/"),
            os.getenv("ZERO_AGENT_TOKEN", ""),
            os.getenv("ZERO_WEB_PASSWORD", ""),
        )


def required(value, label, limit=128):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise ServiceError(f"请提供有效的{label}（最多 {limit} 个字符）。")
    return value.strip()


def backend_name(value):
    if value not in ("cpu", "npu"):
        raise ServiceError("推理后端应为 CPU 或 NPU。")
    return value
