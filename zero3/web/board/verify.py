"""Acceptance checks for the installed CPU runtime and the password-protected service."""

import argparse
import base64
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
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


def exercise_http():
    password = os.environ["ZERO_WEB_PASSWORD"]
    credentials = base64.b64encode(("admin:" + password).encode("utf-8")).decode()
    request = Request(
        "http://127.0.0.1:8765/api/device", headers={"Authorization": "Basic " + credentials}
    )
    deadline = time.monotonic() + 60
    while True:
        try:
            with urlopen(request, timeout=4) as response:
                state = json.load(response)
            break
        except URLError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)
    if not state.get("online") or "cpu" not in state.get("backends", []):
        raise RuntimeError("服务已响应，设备尚无在线的 CPU 推理后端。")
    print("管理台登录与设备自检通过。可用后端：" + "、".join(state["backends"]))
    if "npu" not in state["backends"]:
        print("当前硬件未报告可用 NPU。RK3566 的启用方法见 README。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("check", choices=("cpu", "http"))
    args = parser.parse_args()
    (exercise_cpu if args.check == "cpu" else exercise_http)()
