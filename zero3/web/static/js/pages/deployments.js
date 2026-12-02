import {
  delay,
  sameId,
  segment
} from "../api.js";
import {
  badge,
  backendLabel,
  button,
  confirmAction,
  el,
  empty,
  head,
  modelTitle,
  row,
  toast
} from "../ui.js";
import {
  deploymentDialog
} from "../components/deploy.js";
export const statusName = s => ({
  running: "运行中",
  stopped: "已停止",
  failed: "失败",
  unknown: "状态未知",
  starting: "启动中",
  stopping: "停止中"
} [s] || s || "未知");

function fingerprint(instances) {
  return JSON.stringify(instances.map(r => [r.id, r.model_id, r.name, r.version, r.backend, r
    .active_backend, r.status, r.error
  ]).sort((a, b) => String(a[0]).localeCompare(String(b[0]))));
}
async function observe(ctx, initial, feedback) {
  const before = fingerprint(initial);
  const paused = () => document.hidden || Boolean(document.querySelector("dialog[open]")) || ctx
    .writing();
  try {
    while (!ctx.signal.aborted) {
      await delay(4000, ctx.signal);
      if (paused()) continue;
      try {
        const current = await ctx.get("/api/deployments");
        if (paused() || ctx.signal.aborted) continue;
        feedback.textContent = "";
        if (fingerprint(current) !== before) {
          ctx.refresh();
          return;
        }
      } catch (e) {
        if (!ctx.signal.aborted) feedback.textContent = "自动刷新失败：" + e.message;
      }
    }
  } catch (e) {
    if (!ctx.signal.aborted) feedback.textContent = e.message;
  }
}
export async function deployments(ctx) {
  const [runs, models] = await Promise.all([ctx.get("/api/deployments"), ctx.get("/api/models")]);
  const root = el("div", {}, head("部署总览", runs.length + " 个部署实例 · " + runs.filter(r => r.status ===
    "running").length + " 个运行中", row(button("刷新", ctx.refresh, "", "refresh"), button("选择模型部署",
    () => ctx.go("models"), "primary", "plus"))));
  const feedback = el("p", {
    class: "error",
    role: "status"
  });
  root.append(feedback);
  void observe(ctx, runs, feedback);
  if (!runs.length) {
    root.append(empty("尚未部署模型", "从模型仓库选择一个版本和推理后端，即可创建部署实例。", null, "deployments"));
    return root;
  }
  const list = el("div", {
    class: "panel"
  });
  for (const run of runs) {
    const m = models.find(v => sameId(v.id, run.model_id)) || {
      id: run.model_id,
      name: run.name,
      version: run.version,
      backends: []
    };
    const url = "/api/deployments/" + segment(run.id);
    const working = ["starting", "stopping", "unknown"].includes(run.status);
    const start = button("启动", () => deploymentDialog(ctx, m, run), "primary", "start");
    const stop = button("停止", async () => {
      stop.disabled = true;
      err.textContent = "";
      try {
        await ctx.write(url + "/stop", "POST", {});
        toast("实例已停止");
        ctx.refresh();
      } catch (e) {
        if (!ctx.signal.aborted) err.textContent = e.message;
      } finally {
        stop.disabled = false;
      }
    }, "", "stop");
    const remove = button("删除", () => confirmAction("删除部署实例", "将" + (run.status === "running" ?
        "停止此实例并" : "") + "删除 " + m.name + " " + m.version + " 的部署记录。仓库中的版本可以再次部署。", run.status ===
      "running" ? "停止并删除" : "删除部署", async () => {
        if (run.status === "running") await ctx.write(url + "/stop", "POST", {});
        await ctx.write(url, "DELETE");
        toast("部署实例已删除");
        ctx.refresh();
      }), "danger", "trash");
    const power = run.status === "running" ? stop : start;
    power.disabled = working;
    remove.disabled = working;
    const err = el("p", {
      class: "error",
      role: "alert"
    }, run.error || "");
    list.append(el("article", {
        class: "entry"
      }, el("div", {
        class: "stack"
      }, modelTitle(m, true, (m.version || "") + " · " + backendLabel(run.active_backend || run
        .backend)), err),
      row(badge(statusName(run.status), run.status === "running" ? "live" : run.status ===
        "failed" ? "bad" : ""), power, button("调试", () => ctx.go("debug", {
        model: m.id,
        deployment: run.id
      }), "quiet"), button("日志", () => ctx.go("logs", {
        model_id: m.id
      }), "quiet"), remove)));
  }
  root.append(list);
  return root;
}
