"""Isolated HTTP console and controllable conversion workers for browser tests."""

from contextlib import contextmanager
from pathlib import Path
from shutil import copyfile
from threading import Event, Thread
from unittest.mock import patch
from zipfile import ZipFile

from werkzeug.serving import make_server

from zero3.web.api import create_app
from zero3.web.config import Settings

EXAMPLE_ARCHIVE = Path(__file__).resolve().parents[4] / "docs/examples/conv-demo-rk3566.zip"
TEST_PASSWORD = "browser-regression"
FAILING_SOURCE = "# Deliberate browser test fixture failure"
EXPORT_ERROR = "测试导出失败"


class ConversionFixtures:
    def __init__(self, directory):
        self.directory = directory
        self.allow_export = Event()
        self.allow_compile = Event()

    def export(self, job_dir):
        source = (job_dir / "model.py").read_text(encoding="utf-8").strip()
        if source == FAILING_SOURCE:
            raise RuntimeError(EXPORT_ERROR)
        if not self.allow_export.wait(timeout=30):
            raise TimeoutError("Browser did not release ONNX export")
        copyfile(self.directory / "check.onnx", job_dir / "output.onnx")

    def compile(self, job_dir):
        if not self.allow_compile.wait(timeout=30):
            raise TimeoutError("Browser did not release RKNN compilation")
        source = (job_dir / "input.onnx").read_bytes()
        if source != (self.directory / "check.onnx").read_bytes():
            raise ValueError("RKNN compilation did not receive the exported ONNX")
        copyfile(self.directory / "check.rknn", job_dir / "output.rknn")


@contextmanager
def serve_console(directory):
    with ZipFile(EXAMPLE_ARCHIVE) as example:
        for name in ("check.onnx", "check.rknn", "model.py", "sample.npz", "synthetic.pt"):
            (directory / name).write_bytes(example.read(name))

    workers = ConversionFixtures(directory)
    environment = {"stages": {kind: {"ready": True} for kind in ("onnx", "rknn")}}
    # The installation workflow exercises real conversion independently. Keep
    # the HTTP, scheduler, storage and CPU inference paths live in this suite.
    with (
        patch("zero3.web.api.converter_environment", return_value=environment),
        patch("zero3.web.conversion.jobs.run_onnx", new=workers.export),
        patch("zero3.web.conversion.jobs.run_rknn", new=workers.compile),
    ):
        app = create_app(Settings(directory / "state", directory, password=TEST_PASSWORD))
        tasks = app.extensions["zero_tasks"]
        try:
            with make_server("127.0.0.1", 0, app, threaded=True) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    yield f"http://127.0.0.1:{server.server_port}", workers
                finally:
                    server.shutdown()
                    thread.join()
        finally:
            workers.allow_export.set()
            workers.allow_compile.set()
            tasks.pool.shutdown()
