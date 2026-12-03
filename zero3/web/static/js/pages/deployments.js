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
  caption,
  panel,
  select,
  field,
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
  const root = el("div", {class:"content deploy-view"}, head("部署运行", "选择模型版本、推理后端并管理部署实例。", row(button("刷新", ctx.refresh, "", "refresh"), button("选择模型部署",
    () => ctx.go("models"), "primary", "plus"))));
  if (models.length) {
    const selected = models.find(m=>sameId(m.id,ctx.params.get("model"))) || models[0];
    const pick = select(models.map(m=>[m.id,m.name+" · "+m.version]),selected.id,"选择模型");
    pick.onchange=()=>ctx.go("deployments",{model:pick.value});
    const current = runs.find(r=>sameId(r.model_id,selected.id));
    const busy = current && ["starting","stopping","unknown"].includes(current.status);
    const operate = current?.status==="running"
      ? button("进入推理调试",()=>ctx.go("monitor",{model:selected.id,deployment:current.id}),"primary","start")
      : button(current?"启动实例":"创建部署",()=>deploymentDialog(ctx,selected,current),"primary","start");
    operate.disabled=Boolean(busy);
    root.append(el("div",{class:"deploy-config"},
      panel(el("h2",{},"选择模型"),field("模型版本",pick),row(...selected.backends.map(k=>badge(backendLabel(k),k==="cpu"?"format-cpu":"format-npu")))),
      panel(el("h2",{},"部署配置"),caption("按模型文件及设备实际支持的后端选择 CPU / NPU。每个模型版本最多一个部署实例。"),operate,
        current?.status==="running"?caption("如需切换后端，请先在下方停止实例，再重新启动。"):caption("创建后可在实例列表启动，运行后进入推理测试。")),
      panel(el("h2",{},"运行状态"),badge(current?statusName(current.status):"未部署",current?.status==="running"?"live":""),caption("运行后端："+(current?backendLabel(current.active_backend||current.backend):"—")),caption("实时 FPS / 运行时长：待接口接入"))
    ));
  }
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
  const list = el("div", {class: "panel deployment-table"},el("h2",{},"部署实例列表（"+runs.length+"）"));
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
