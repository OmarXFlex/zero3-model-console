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
    from ..conversion.environment import DEFAULT_IMAGE, converter_environment
    from ..conversion.launcher import verify_pipeline, verify_worker_access

    state = converter_environment()
    require_converters(state)
    if set(state["images"].values()) == {DEFAULT_IMAGE}:
        verify_pipeline()
        print("单镜像自检通过。ONNX 数值与参考卷积一致，已编译 RK3566 RKNN 文件。", flush=True)
        return
    for stage in ("onnx", "rknn"):
        verify_worker_access(stage)
        print(f"管理服务账号已启动 {stage.upper()} 容器并加载转换工具。", flush=True)


def exercise_npu(fixtures):
    """Run the downloadable acceptance convolution through the real board backend."""
    import numpy as np

    from ..edge_runtime import open_session

    shape = [1, 1, 4, 4]
    io = {
        "inputs": [{"name": "x", "dtype": "float32", "shape": shape, "layout": "nchw"}],
        "outputs": [{"name": "y", "dtype": "float32", "shape": shape}],
    }
    with np.load(fixtures / "sample.npz", allow_pickle=False) as archive:
        sample = archive["x"]
    session = open_session(fixtures / "check.rknn", "npu", io)
    try:
        output = session.run({"x": sample})["y"]
        np.testing.assert_allclose(output, sample * 0.5 - 1, rtol=1e-3, atol=1e-3)
    finally:
        session.close()
    print("RK3566 NPU 已完成卷积推理，16 个结果均通过数值比对。")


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
        print("运行中的管理服务已确认 ONNX 导出与 RKNN 编译均已就绪。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    checks = {
        "cpu": exercise_cpu,
        "converters": exercise_workers,
        "http": exercise_http,
        "http-full": lambda: exercise_http(require_images=True),
    }
    parser.add_argument("check", choices=[*checks, "npu"])
    parser.add_argument("--fixtures", type=Path, help="验收产物中 check.rknn 和 sample.npz 所在目录")
    args = parser.parse_args()
    if args.check == "npu":
        if not args.fixtures:
            parser.error("npu 检查需要 --fixtures 指定验收产物目录")
        exercise_npu(args.fixtures)
    else:
        checks[args.check]()
