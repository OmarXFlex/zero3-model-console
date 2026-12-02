"""Acceptance checks for the installed inference runtime, converters and web service."""

import argparse
import base64
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def exercise_cpu():
    import numpy as np
    import onnx
    from onnx import TensorProto, helper

    from ..edge_runtime import open_session

    ports = [helper.make_tensor_value_info(name, TensorProto.FLOAT, [3]) for name in ("x", "y")]
    graph = helper.make_graph(
        [helper.make_node("Neg", ["x"], ["y"])], "install-check", ports[:1], ports[1:]
    )
    model = helper.make_model(graph, ir_version=8, opset_imports=[helper.make_opsetid("", 17)])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "check.onnx"
        onnx.save(model, path)
        session = open_session(path, "cpu")
        try:
            sample = np.array([-2, 0, 3], dtype=np.float32)
            np.testing.assert_array_equal(session.run({"x": sample})["y"], -sample)
        finally:
            session.close()
    print("ONNX Runtime CPU 数值自检通过。")


def require_converters(state):
    missing = []
    for stage in ("onnx", "rknn"):
        status = state.get("stages", {}).get(stage, {})
        if not status.get("ready"):
            missing.append(
                f"{stage.upper()}：{status.get('reason') or '服务未返回此步骤的就绪状态。'}"
            )
    if missing:
        raise RuntimeError("转换环境检查失败。\n" + "\n".join(missing))


def exercise_workers():
    from ..conversion.launcher import converter_environment, verify_worker_access

    require_converters(converter_environment())
    for stage in ("onnx", "rknn"):
        verify_worker_access(stage)
        print(f"管理服务账号已启动 {stage.upper()} 容器并加载转换工具。", flush=True)


def service_state(path):
    password = os.environ["ZERO_WEB_PASSWORD"]
    credentials = base64.b64encode(("admin:" + password).encode("utf-8")).decode()
    request = Request(
        "http://127.0.0.1:8765" + path, headers={"Authorization": "Basic " + credentials}
    )
    deadline = time.monotonic() + 60
    while True:
        try:
            with urlopen(request, timeout=12) as response:
                return json.load(response)
        except HTTPError:
            raise
        except (TimeoutError, URLError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def exercise_http(require_images=False):
    state = service_state("/api/device")
    if not state.get("online") or "cpu" not in state.get("backends", []):
        raise RuntimeError("服务已响应，设备尚无在线的 CPU 推理后端。")
    print("管理台登录与设备自检通过。可用后端：" + "、".join(state["backends"]))
    if "npu" not in state["backends"]:
        print("当前硬件未报告可用 NPU。RK3566 的启用方法见 README。")
    if require_images:
        require_converters(service_state("/api/conversions/environment"))
        print("运行中的管理服务已确认 ONNX 和 RKNN 转换镜像就绪。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    checks = {
        "cpu": exercise_cpu,
        "converters": exercise_workers,
        "http": exercise_http,
        "http-full": lambda: exercise_http(require_images=True),
    }
    parser.add_argument("check", choices=checks)
    args = parser.parse_args()
    checks[args.check]()
