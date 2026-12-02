"""Exercise both production workers inside the installed converter image."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

MODEL = """import torch
from torch import nn
OUTPUT_NAMES = ["y"]
def build_model(config):
    return nn.Conv2d(1, 1, kernel_size=1)
def example_inputs(config):
    return {"x": torch.arange(16, dtype=torch.float32).reshape(1, 1, 4, 4)}
"""


def prepare(folder):
    import torch

    (folder / "model.py").write_text(MODEL, encoding="utf-8")
    (folder / "config.json").write_text("{}", encoding="utf-8")
    torch.save({"weight": torch.full((1, 1, 1, 1), 0.5), "bias": torch.tensor([-1.0])},
               folder / "weights.pth")

def evaluate(folder):
    import numpy as np
    import onnxruntime as ort

    sample = np.arange(16, dtype=np.float32).reshape(1, 1, 4, 4)
    session = ort.InferenceSession(str(folder / "input.onnx"), providers=["CPUExecutionProvider"])
    np.testing.assert_allclose(session.run(["y"], {"x": sample})[0], 0.5 * sample - 1)


def check(folder):
    # Release each framework's memory before starting the next ARM board process.
    subprocess.run([sys.executable, "-IBu", __file__, "prepare", str(folder)], check=True)
    arguments = ["--input", str(folder), "--output", str(folder)]
    worker = str(Path(__file__).with_name("worker.py"))
    subprocess.run([sys.executable, "-IBu", worker, "onnx", *arguments], check=True)
    (folder / "output.onnx").rename(folder / "input.onnx")
    subprocess.run([sys.executable, "-IBu", __file__, "evaluate", str(folder)], check=True)
    subprocess.run([os.environ["ZERO3_RKNN_PYTHON"], "-IBu", worker, "rknn", *arguments], check=True)
    binary = folder / "output.rknn"
    with binary.open("rb") as stream:
        if stream.read(4) != b"RKNN" or binary.stat().st_size < 256:
            raise RuntimeError("RK3566 编译产物校验失败。")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        {"prepare": prepare, "evaluate": evaluate}[sys.argv[1]](Path(sys.argv[2]))
    else:
        with TemporaryDirectory() as temporary:
            check(Path(temporary))
