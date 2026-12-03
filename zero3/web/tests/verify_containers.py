"""Verify both container conversions and authenticated downloads on an installed service."""

import argparse
import base64
import io
import json
import os
import subprocess
import time
from contextlib import closing
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
import onnxruntime as ort
from werkzeug.test import EnvironBuilder

SOURCE = """import torch
from torch import nn

OUTPUT_NAMES = ["y"]

def build_model(config):
    return nn.Conv2d(1, 1, kernel_size=1)

def example_inputs(config):
    return {"x": torch.arange(16, dtype=torch.float32).reshape(1, 1, 4, 4)}
"""


def request(path, fields=None, *, metadata=None, ticket=None):
    encoded = base64.b64encode(("admin:" + os.environ["ZERO_WEB_PASSWORD"]).encode()).decode()
    headers = {"Authorization": "Basic " + encoded}
    body = None
    if ticket:
        headers["X-Job-Reservation"] = ticket
    if metadata is not None:
        body = json.dumps(metadata).encode()
        headers["Content-Type"] = "application/json"
    if fields is not None:
        with closing(
            EnvironBuilder(method="POST", data=fields, content_type="multipart/form-data")
        ) as builder:
            env = builder.get_environ()
            body = env["wsgi.input"].read()
            headers["Content-Type"] = env["CONTENT_TYPE"]
    with urlopen(Request("http://127.0.0.1:8765" + path, body, headers), timeout=30) as response:
        raw = response.read()
        return json.loads(raw) if response.headers.get_content_type() == "application/json" else raw


def convert(stage, fields):
    size = sum(value[0].getbuffer().nbytes for value in fields.values() if isinstance(value, tuple))
    ticket = request("/api/jobs/reservations", metadata={
        "kind": stage, "bytes": size, "source_job": fields.get("source_job"),
    })["id"]
    job = request("/api/conversions/" + stage, fields, ticket=ticket)
    assert job["id"] == ticket
    deadline = time.monotonic() + 1500
    while job["status"] in ("queued", "running"):
        if time.monotonic() > deadline:
            raise TimeoutError(f"{stage}: conversion timed out")
        time.sleep(1)
        job = request("/api/jobs/" + job["id"])
    if job["status"] != "succeeded":
        raise RuntimeError(job["error"])
    return job["id"], request(job["download_url"])


def report_sample_rss(onnx_file, sample_bytes, sample):
    pid = subprocess.check_output(
        ["systemctl", "show", "-p", "MainPID", "--value", "zero3-model-console.service"],
        text=True,
    ).strip()
    status = Path(f"/proc/{pid}/status")

    def rss_kib():
        for line in status.read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
        raise RuntimeError("Could not read the service process RSS")

    unloaded = rss_kib()
    model = request("/api/models", {
        "name": "B1 resource sample", "version": "1", "backend": "cpu",
        "artifact": (io.BytesIO(onnx_file), "check.onnx"),
    })
    deployment = request("/api/deployments", metadata={"model_id": model["id"], "backend": "cpu"})
    endpoint = "/api/deployments/" + deployment["id"]
    request(endpoint + "/start", metadata={})
    try:
        result = request(endpoint + "/infer", {"file": (io.BytesIO(sample_bytes), "sample.npz")})
        np.testing.assert_allclose(result["outputs"][0]["values"], (sample * 0.5 - 1).ravel())
        print(f"B1_RESOURCE idle_rss_kib={unloaded} sample_cpu_rss_kib={rss_kib()}")
    finally:
        request(endpoint + "/stop", metadata={})


def main(destination, *, report_resources=False):
    destination.mkdir(exist_ok=True, parents=True)
    script = (
        "import sys,torch; "
        "state={'weight': torch.full((1,1,1,1), 0.5), 'bias': torch.tensor([-1.])}; "
        "torch.save(state, sys.stdout.buffer)"
    )
    weights = subprocess.check_output(
        [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--entrypoint",
            "python3",
            request("/api/conversions/environment")["images"]["onnx"],
            "-IB",
            "-c",
            script,
        ]
    )
    sample = np.arange(16, dtype=np.float32).reshape(1, 1, 4, 4)
    sample_file = io.BytesIO()
    np.savez(sample_file, x=sample)
    sample_bytes = sample_file.getvalue()
    first, onnx_file = convert(
        "onnx",
        {
            "name": "CPU-NPU-check",
            "version": "1",
            "source": SOURCE,
            "weights": (io.BytesIO(weights), "synthetic.pt"),
            "sample": (io.BytesIO(sample_bytes), "x.npz"),
        },
    )
    session = ort.InferenceSession(onnx_file, providers=["CPUExecutionProvider"])
    np.testing.assert_allclose(session.run(["y"], {"x": sample})[0], sample * 0.5 - 1)
    _, rknn_file = convert("rknn", {"source_job": first})
    if len(rknn_file) < 256 or rknn_file[:4] != b"RKNN":
        raise ValueError("The downloaded RKNN container is missing its format header.")
    for name, data in {
        "model.py": SOURCE.encode(),
        "synthetic.pt": weights,
        "sample.npz": sample_bytes,
        "check.onnx": onnx_file,
        "check.rknn": rknn_file,
    }.items():
        (destination / name).write_bytes(data)
    print(
        f"Validated both HTTP downloads: {len(onnx_file)} ONNX bytes and {len(rknn_file)} RKNN bytes."
    )
    if report_resources:
        report_sample_rss(onnx_file, sample_bytes, sample)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--report-resources", action="store_true")
    args = parser.parse_args()
    main(args.destination, report_resources=args.report_resources)
