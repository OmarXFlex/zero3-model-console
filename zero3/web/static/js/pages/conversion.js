import {
  delay,
  sameId,
  terminal
} from "../api.js";
import {
  button,
  caption,
  el,
  head,
  panel,
  row,
  toast
} from "../ui.js";
import {
  jobView,
  loadConversions
} from "../components/conversion/history.js";
import {
  onnxForm
} from "../components/conversion/onnx.js";
import {
  rknnForm
} from "../components/conversion/rknn.js";

export async function conversion(ctx) {
  const [models, initialJobs, environment] = await Promise.all([
    ctx.get("/api/models"),
    loadConversions(ctx),
    ctx.get("/api/conversions/environment").catch(() => null)
  ]);
  let jobs = initialJobs;
  let watching = false;
  const tracked = {
    onnx: null,
    rknn: null
  };
  const first = onnxForm(ctx, (job, name, version) => queued("onnx", job, name, version));
  const second = rknnForm(ctx, models, (job, name, version) => queued("rknn", job, name, version));
  const step1 = button("1　导出 ONNX", () => show(1));
  const step2 = button("2　编译 RKNN", () => show(2));
  const tabs = el("div", {
    class: "tabs",
    "aria-label": "转换步骤"
  }, step1, step2);
  const list = el("div", {
    class: "stack"
  });
  const pollError = el("p", {
    class: "error",
    role: "alert"
  });
  const history = panel(el("h2", {}, "转换任务"), list, pollError, row(button("刷新任务", refresh, "quiet",
    "refresh")));

  function show(step) {
    first.node.hidden = step !== 1;
    second.node.hidden = step !== 2;
    step1.setAttribute("aria-pressed", String(step === 1));
    step2.setAttribute("aria-pressed", String(step === 2));
  }

  function continueWith(job) {
    second.selectExport(job);
    show(2);
    second.node.scrollIntoView({
      block: "start"
    });
  }

  function paint() {
    second.setJobs(jobs);
    const blocks = jobs.map(job => jobView(job, continueWith));
    list.replaceChildren(...(blocks.length ? blocks : [caption("尚无转换任务。")]));
    for (const [kind, form] of [
        ["onnx", first],
        ["rknn", second]
      ]) {
      const job = jobs.find(j => sameId(j.id, tracked[kind]));
      if (job) form.progress.replaceChildren(jobView(job, continueWith));
    }
  }
  async function fetchJobs() {
    jobs = await loadConversions(ctx);
    if (!ctx.signal.aborted) paint();
  }
  async function watch() {
    if (watching) return;
    watching = true;
    try {
      while (jobs.some(j => !terminal(j.status))) {
        await delay(900, ctx.signal);
        await fetchJobs();
      }
      pollError.textContent = "";
    } catch (e) {
      if (!ctx.signal.aborted) pollError.textContent = e.message;
    } finally {
      watching = false;
    }
  }
  async function refresh() {
    try {
      await fetchJobs();
      void watch();
    } catch (e) {
      if (!ctx.signal.aborted) pollError.textContent = e.message;
    }
  }

  function queued(kind, job, name, version) {
    tracked[kind] = job.id;
    jobs = [{
      ...job,
      kind,
      status: job.status || "queued",
      name,
      version
    }, ...jobs.filter(j => !sameId(j.id, job.id))];
    paint();
    void watch();
    toast("已提交转换任务");
  }
  second.initialize(jobs);
  paint();
  show(Number(ctx.params.get("step")) === 2 ? 2 : 1);
  void watch();
  return el("div", {
      class: "content"
    },
    head("模型转换", "每一步都生成独立的模型文件，可分别下载。"),
    environment?.docker_cli === false ? el("p", {
      class: "notice",
      role: "status"
    }, "本机转换需要 Docker Linux 引擎及转换镜像，规范和模板可直接查看、下载。") : null,
    tabs, first.node, second.node, history
  );
}
