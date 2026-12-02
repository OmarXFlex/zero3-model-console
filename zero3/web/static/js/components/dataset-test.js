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

export function datasetTest(ctx, run, device, beginResult) {
  const enabled = run?.status === "running";
  const path = el("input", {
    type: "text",
    required: true,
    placeholder: device.dataset_root || "输入数据集的本机绝对路径",
    spellcheck: "false"
  });
  const submit = el("button", {
    type: "submit",
    class: "primary",
    disabled: !enabled
  }, "运行数据集测试");
  const err = el("p", {
      class: "error",
      role: "alert"
    }),
    report = el("div", {
      class: "stack",
      role: "status"
    });
  const form = el("form", {
    class: "stack"
  }, field("数据集本机路径", path, device.dataset_root ? "管理服务所在主机的数据集目录为 " + device.dataset_root + "。" :
    "填写管理服务所在主机可读取的样本文件或目录路径。"), row(submit), err);
  const outer = panel(el("h2", {}, "数据集测试"), form, report);
  let nextWatch = 0;
  async function watch(id, publish = beginResult()) {
    const seq = ++nextWatch;
    submit.disabled = true;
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
        } else if (progress != null) progressText = " · " + progress;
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
          publish(r.preview, first ? "数据集样本 " + first.name : "数据集首个成功样本");
        }
        if (r.samples?.length) {
          const tbody = el("tbody");
          for (const s of r.samples) tbody.append(el("tr", {}, el("td", {}, s.name || s.path || "—"),
            el("td", {}, s.error || "推理成功"), el("td", {}, s.elapsed_ms != null ? Number(s
              .elapsed_ms).toFixed(3) : "—")));
          report.append(el("details", {}, el("summary", {}, "样本结果"), el("div", {
            class: "scroll-table"
          }, el("table", {}, el("thead", {}, el("tr", {}, ["样本", "结果", "耗时 ms"].map(s => el(
            "th", {}, s)))), tbody))));
        }
        if (r.samples_truncated) report.append(caption("此处仅预览部分样本，完整结果见测试报告。"));
        if (r.report_url) report.append(row(assetLink(r.report_url, "下载完整测试报告")));
      }
    } catch (e) {
      if (!ctx.signal.aborted) {
        err.textContent = e.message;
        report.append(button("重新读取任务", () => watch(id), "quiet"));
      }
    } finally {
      if (seq === nextWatch) submit.disabled = !enabled;
    }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled || !run) return;
    submit.disabled = true;
    err.textContent = "";
    try {
      const publish = beginResult();
      const job = await ctx.write("/api/deployments/" + segment(run.id) + "/dataset", "POST", {
        path: path.value.trim()
      });
      rememberJob(run.id, job.id);
      await watch(job.id, publish);
    } catch (e) {
      if (!ctx.signal.aborted) err.textContent = e.message;
      submit.disabled = !enabled;
    }
  };
  const old = run && readJob(run.id);
  if (old) void watch(old);
  return outer;
}
