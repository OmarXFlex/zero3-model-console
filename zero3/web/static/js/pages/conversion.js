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
import { conversionAvailability } from "../components/conversion/availability.js";

export async function conversion(ctx) {
  const [models, initialJobs] = await Promise.all([
    ctx.get("/api/models"),
    loadConversions(ctx)
  ]);
  let jobs = initialJobs;
  let watching = false;
  const tracked = {
    onnx: null,
    rknn: null
  };
  const first = onnxForm(ctx, (job, name, version) => queued("onnx", job, name, version));
  const second = rknnForm(ctx, models, (job, name, version) => queued("rknn", job, name, version));
  const availability = conversionAvailability(ctx, {onnx: first.node, rknn: second.node});
  const list = el("div", {
    class: "stack"
  });
  const pollError = el("p", {
    class: "error",
    role: "alert"
  });
  const history = panel(el("div", {class: "between"}, el("h2", {}, "转换任务"),
    button("刷新任务", refresh, "quiet", "refresh")), pollError, list);
  history.classList.add("conversion-history");

  function continueWith(job) {
    second.selectExport(job);
    second.node.querySelector("select").focus();
  }

  function paint() {
    second.setJobs(jobs);
    const blocks = jobs.map(job => jobView(ctx, job, continueWith, paint));
    list.replaceChildren(...(blocks.length ? blocks : [caption("尚无转换任务。")]));
    for (const [kind, form] of [
        ["onnx", first],
        ["rknn", second]
      ]) {
      const job = jobs.find(j => sameId(j.id, tracked[kind]));
      if (job) form.progress.replaceChildren(jobView(ctx, job, continueWith, paint));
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
  if (ctx.params.get("step") === "2") requestAnimationFrame(() => {
    if (second.node.isConnected) second.node.querySelector("select").focus();
  });
  void watch();
  return el("div", {
      class: "content conversion-view"
    },
    head("模型转换", null, availability),
    el("div", {class: "conversion-steps"}, first.node, second.node), history
  );
}
