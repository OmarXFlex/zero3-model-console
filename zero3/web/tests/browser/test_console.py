"""Exercise the web console in Chromium against an isolated real manager."""

import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from zero3.web.tests.browser.fixtures import (
    EXPORT_ERROR,
    FAILING_SOURCE,
    TEST_PASSWORD,
    serve_console,
)


class BrowserConsoleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = cls.enterClassContext(sync_playwright())
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)
        expect.set_options(timeout=10_000)

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="zero3-browser-")))
        self.base, self.workers = self.enterContext(serve_console(self.root))
        context = self.browser.new_context(
            accept_downloads=True,
            http_credentials={"username": "admin", "password": TEST_PASSWORD},
        )
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.page.set_default_timeout(10_000)
        self.page_errors = []
        self.page.on("pageerror", lambda error: self.page_errors.append(str(error)))

    def tearDown(self):
        self.assertEqual(self.page_errors, [])

    def named_card(self, selector, name):
        heading = self.page.get_by_role("heading", name=name, exact=True)
        return self.page.locator(selector).filter(has=heading)

    def import_onnx(self, name):
        self.page.goto(self.base + "/#/models")
        self.page.get_by_role("button", name="导入模型", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="导入模型")
        dialog.get_by_label("模型名称", exact=True).fill(name)
        dialog.get_by_label("ONNX 模型文件", exact=True).set_input_files(self.root / "check.onnx")
        dialog.get_by_role("button", name="导入模型", exact=True).click()
        card = self.named_card("article.model-card", name)
        expect(card.get_by_text("ONNX · CPU", exact=True)).to_be_visible()
        return card

    def create_cpu_deployment(self, model_name, card):
        card.get_by_role("button", name="部署", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="部署模型版本")
        dialog.get_by_role("radio", name=re.compile("^CPU")).check()
        dialog.get_by_role("button", name="确认部署", exact=True).click()
        instance = self.named_card("article.entry", model_name)
        expect(instance.get_by_text("已停止", exact=True)).to_be_visible()
        return instance

    def start_cpu(self, instance):
        instance.get_by_role("button", name="启动", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="启动部署实例")
        confirm = dialog.get_by_role("button", name="确认启动", exact=True)
        expect(confirm).to_be_enabled()
        expect(dialog.get_by_role("radio", name=re.compile("^CPU"))).to_be_checked()
        confirm.click()
        expect(instance.get_by_text("运行中", exact=True)).to_be_visible()

    def download(self, link):
        with self.page.expect_download() as pending:
            link.click()
        download = pending.value
        return download.suggested_filename, download.path().read_bytes()

    def test_import_onnx_and_rknn_and_start_stop_cpu(self):
        name = "部署验收模型"
        card = self.import_onnx(name)
        card.get_by_role("button", name="管理文件", exact=True).click()
        dialog = self.page.get_by_role("dialog", name="管理模型文件")
        expect(dialog.get_by_role("radio", name=re.compile("^NPU"))).to_be_checked()
        dialog.get_by_label(re.compile("^RKNN 编译模型")).set_input_files(self.root / "check.rknn")
        expect(dialog.locator(".tensor-preview")).to_contain_text("float32 [1, 1, 4, 4]")
        dialog.get_by_role("button", name="保存文件", exact=True).click()
        expect(card.get_by_text("RKNN · NPU", exact=True)).to_be_visible()
        expect(card.get_by_text("ONNX · CPU", exact=True)).to_be_visible()

        instance = self.create_cpu_deployment(name, card)
        self.start_cpu(instance)
        instance.get_by_role("button", name="停止", exact=True).click()
        expect(instance.get_by_text("已停止", exact=True)).to_be_visible()
        self.page.reload()
        expect(instance.get_by_text("已停止", exact=True)).to_be_visible()
        self.start_cpu(instance)

    def test_batch_report_preview_and_download(self):
        name = "批测验收模型"
        instance = self.create_cpu_deployment(name, self.import_onnx(name))
        self.start_cpu(instance)
        instance.get_by_role("button", name="调试", exact=True).click()
        heading = self.page.get_by_role("heading", name="数据集测试", exact=True)
        batch = self.page.locator(".panel").filter(has=heading)
        invalid = self.root / "invalid.npy"
        invalid.write_bytes(b"invalid tensor")
        batch.get_by_label(re.compile("^本地样本文件")).set_input_files(
            [self.root / "sample.npz", invalid]
        )
        batch.get_by_role("button", name="运行数据集测试", exact=True).click()
        for summary in ("样本 2", "成功 1", "失败 1"):
            expect(batch.get_by_text(summary, exact=True)).to_be_visible()
        batch.get_by_text("样本结果", exact=True).click()
        good = batch.get_by_role("row").filter(has_text="sample.npz")
        expect(good.get_by_text("推理成功", exact=True)).to_be_visible()
        expect(batch.get_by_role("row").filter(has_text="invalid.npy")).to_be_visible()

        link = batch.get_by_role("link", name="下载完整测试报告", exact=True)
        filename, report = self.download(link)
        self.assertEqual(filename, "samples.jsonl")
        rows = [json.loads(line) for line in report.decode("utf-8").splitlines()]
        self.assertEqual(len(rows), 2)
        by_name = {row["name"]: row for row in rows}
        self.assertFalse(by_name["sample.npz"].get("error"))
        self.assertGreaterEqual(by_name["sample.npz"]["elapsed_ms"], 0)
        self.assertTrue(by_name["invalid.npy"]["error"])

    def submit_export(self, name, source):
        form = self.page.locator("#convert-onnx")
        form.get_by_label("模型名称", exact=True).fill(name)
        form.get_by_label("粘贴 model.py 代码", exact=True).fill(source)
        form.get_by_label(re.compile("^PyTorch 权重")).set_input_files(self.root / "synthetic.pt")
        self.page.get_by_role("button", name="导出 ONNX", exact=True).click()

    def conversion_job(self, name, kind):
        title = self.page.get_by_text(name + " v1.0", exact=True)
        stage = self.page.get_by_text(re.compile(rf"^{kind} ·"))
        return self.page.locator(".conversion-history .job").filter(has=title).filter(has=stage)

    def test_two_conversion_steps_show_progress_error_and_downloads(self):
        self.page.goto(self.base + "/#/conversion")
        name = "两步转换验收"
        self.submit_export(name, (self.root / "model.py").read_text(encoding="utf-8"))
        onnx_job = self.conversion_job(name, "ONNX")
        expect(onnx_job.get_by_text("执行中", exact=True)).to_be_visible()

        # The running export occupies the conversion worker until both states are visible.
        self.submit_export("导出错误验收", FAILING_SOURCE)
        failed_job = self.conversion_job("导出错误验收", "ONNX")
        expect(failed_job.get_by_text("排队中", exact=True)).to_be_visible()
        self.workers.allow_export.set()
        expect(failed_job.get_by_text("失败", exact=True)).to_be_visible()
        expect(failed_job.get_by_text(EXPORT_ERROR, exact=True)).to_be_visible()
        expect(onnx_job.get_by_text("已完成", exact=True)).to_be_visible()
        _, onnx = self.download(onnx_job.get_by_role("link", name="下载 ONNX", exact=True))
        self.assertEqual(onnx, (self.root / "check.onnx").read_bytes())

        onnx_job.get_by_role("button", name="用于第二步", exact=True).click()
        self.page.get_by_role("button", name="编译为 RKNN", exact=True).click()
        rknn_job = self.conversion_job(name, "RKNN")
        expect(rknn_job.get_by_text("执行中", exact=True)).to_be_visible()
        self.workers.allow_compile.set()
        expect(rknn_job.get_by_text("已完成", exact=True)).to_be_visible()
        _, rknn = self.download(rknn_job.get_by_role("link", name="下载 RKNN", exact=True))
        self.assertEqual(rknn, (self.root / "check.rknn").read_bytes())
