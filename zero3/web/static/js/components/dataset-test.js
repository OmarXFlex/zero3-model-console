import { submitJob } from "../job-upload.js";
import { retentionControl } from "./job-retention.js";
import {
  delay,
  jobStatus,
  segment,
  terminal
} from "../api.js";
import {
  assetLink,
  badge,
  button,
  caption,
  el,
  field,
  panel,
  row
} from "../ui.js";

function readJob(id) {
  try {
    return sessionStorage.getItem("dataset-job:" + id) || "";
  } catch {
    return "";
  }
}

function rememberJob(id, job) {
  try {
    sessionStorage.setItem("dataset-job:" + id, job);
  } catch {
    /* 部分浏览器禁用会话存储。 */
  }
}

export function datasetTest(ctx, run, beginResult) {
  const enabled = run?.status === "running";
  const maxFiles = 1000;
  const maxMiB = 256;
  const limits = "每批最多 " + maxFiles + " 个样本，文件合计最多 " + maxMiB + " MiB。";
  const files = el("input", {
    type: "file",
    name: "files",
    accept: ".npy,.npz",
    multiple: true
  });
  const directory = el("input", {
    type: "file",
    "aria-label": "数据集文件夹",
    webkitdirectory: true,
    multiple: true,
    hidden: true
  });
  const pickFolder = button("选择文件夹", () => directory.click(), "quiet");
  const selection = el("p", {class: "caption", "aria-live": "polite"});
  const submit = el("button", {
    type: "submit",
    class: "primary",
    disabled: true
  }, "运行数据集测试");
  const err = el("p", {
      class: "error",
      role: "alert"
    }),
    report = el("div", {
      class: "stack",
      role: "status"
    });
  const form = el("form", {class: "stack sample-form"},
    field("本地样本文件（多选 .npy / .npz）", files), directory, row(submit), selection, err);
  files.title = limits;
  const outer = panel(el("div", {class: "between"}, el("h2", {}, "数据集测试"),
    "webkitdirectory" in directory && pickFolder), form, report);
  let selected = [];
  let validSelection = false;
  let busy = false;
  let nextWatch = 0;

  function setBusy(value) {
    busy = value;
    files.disabled = directory.disabled = pickFolder.disabled = value;
    submit.disabled = value || !enabled || !validSelection;
  }

  function choose(input, other) {
    if (!input.files.length) return;
    other.value = "";
    const picked = Array.from(input.files);
    selected = picked.filter(file => /\.(npy|npz)$/i.test(file.name));
    const ignored = picked.length - selected.length;
    const size = selected.reduce((sum, file) => sum + file.size, 0);
    const folderName = input === directory ? picked[0].webkitRelativePath.split("/")[0] : "";
    const unit = size < 1024 ? [1, "B"] : size < 1024**2 ? [1024, "KiB"] : [1024**2, "MiB"];
    selection.textContent = (folderName ? folderName + " · " : "") + "已选择 " + selected.length +
      " 个样本，共 " + (size / unit[0]).toLocaleString("zh-CN", {maximumFractionDigits: 2}) + " " + unit[1] +
      (ignored ? " · 已跳过 " + ignored + " 个其他格式文件" : "");
    const exceedsLimit = selected.length > maxFiles || size > maxMiB * 1024**2;
    validSelection = selected.length > 0 && !exceedsLimit;
    err.textContent = exceedsLimit ? limits + "请分批选择。" :
      selected.length ? "" : "所选内容中没有 .npy 或 .npz 样本。";
    setBusy(busy);
  }
  files.onchange = () => choose(files, directory);
  directory.onchange = () => choose(directory, files);

  async function watch(id, publish = beginResult(), total = 0) {
    const seq = ++nextWatch;
    setBusy(true);
    err.textContent = "";
    try {
      let job;
      do {
        job = await ctx.get("/api/jobs/" + segment(id));
        if (seq !== nextWatch || ctx.signal.aborted) return;
        const progress = job.progress;
        let progressText = "";
        if (progress && typeof progress === "object") {
          const done = progress.done ?? progress.completed ?? progress.processed;
          if (done != null) progressText = " · " + done + (progress.total != null ? " / " + progress
            .total : "");
        } else if (progress != null) progressText = " · 已处理 " + progress +
          (total ? " / " + total : "") + " 个样本";
        report.replaceChildren(caption("数据集任务 · " + jobStatus(job.status) + progressText));
        if (!terminal(job.status)) await delay(850, ctx.signal);
      } while (!terminal(job.status));
      if (job.error) report.append(el("div", {
        class: "error"
      }, job.error));
      const r = job.result;
      if (r) {
        const summary = row(badge("样本 " + (r.total ?? 0)), badge("成功 " + (r.passed ?? 0), "live"),
          badge("失败 " + (r.failed ?? 0), r.failed ? "bad" : ""));
        report.append(summary);
        if (r.preview) {
          const first = r.samples?.find(sample => !sample.error);
          const name = r.preview_name || first?.name;
          publish(r.preview, name ? "数据集样本 " + name : "数据集首个成功样本");
        }
        if (r.samples?.length) {
          const tbody = el("tbody");
          for (const [i, s] of r.samples.entries()) tbody.append(el("tr", {}, el("td", {}, s.index ?? i + 1),
            el("td", {}, s.name || s.path || "—"),
            el("td", {}, s.error || "推理成功"), el("td", {}, s.elapsed_ms != null ? Number(s
              .elapsed_ms).toFixed(3) : "—")));
          report.append(el("details", {}, el("summary", {}, "样本结果"), el("div", {
            class: "scroll-table"
          }, el("table", {}, el("thead", {}, el("tr", {}, ["序号", "样本", "结果", "耗时 ms"].map(s => el(
            "th", {}, s)))), tbody))));
        }
        if (r.samples_truncated) report.append(caption("此处仅预览部分样本，完整结果见测试报告。"));
        if (r.report_url) report.append(row(assetLink(r.report_url, "下载完整测试报告")));
        if (r.report_url || job.expired) report.append(retentionControl(ctx, job));
      }
    } catch (e) {
      if (seq === nextWatch && !ctx.signal.aborted) {
        err.textContent = e.message;
        report.append(button("重新读取任务", () => watch(id), "quiet"));
      }
    } finally {
      if (seq === nextWatch) setBusy(false);
    }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled || !run) return;
    setBusy(true);
    err.textContent = "";
    report.replaceChildren(caption("正在申请空间并提交 " + selected.length + " 个样本…"));
    try {
      const publish = beginResult();
      const data = new FormData();
      for (const file of selected) data.append("files", file, file.name);
      if (selected.some(file => file.webkitRelativePath)) {
        data.set("display_names", JSON.stringify(selected.map(file => file.webkitRelativePath || file.name)));
      }
      const job = await submitJob(ctx, "dataset", "/api/deployments/" + segment(run.id) + "/dataset", data, run.id);
      rememberJob(run.id, job.id);
      await watch(job.id, publish, selected.length);
    } catch (e) {
      if (!ctx.signal.aborted) {
        err.textContent = e.message;
        report.replaceChildren();
        setBusy(false);
      }
    }
  };
  const old = run && readJob(run.id);
  if (old) void watch(old);
  return outer;
}
