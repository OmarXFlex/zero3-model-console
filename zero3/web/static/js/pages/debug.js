import {
  localURL,
  sameId,
  segment
} from "../api.js";
import {
  backendLabel,
  badge,
  button,
  caption,
  el,
  empty,
  field,
  head,
  identity,
  icon,
  modal,
  panel,
  row,
  select,
  submitForm
} from "../ui.js";
import {
  tensorPanel
} from "../components/tensors.js";
import { shapeText } from "../components/tensor-spec.js";
import {
  datasetTest
} from "../components/dataset-test.js";
import {
  importModel
} from "../components/import-model.js";
import {
  deploymentDialog
} from "../components/deploy.js";
import {
  statusName
} from "./deployments.js";
import { recordInference, inferenceSummary, inferenceHistory } from "../telemetry.js";

function graphPanel(ctx, m) {
  const url = localURL(m.graph_url);
  if (!url) return panel(el("h2", {}, "模型结构图"), caption("此模型版本尚未上传结构图。"), row(button("上传 SVG 结构图", () =>
    importModel(ctx, m), "quiet")));

  function expanded() {
    const d = modal(m.name + " · " + m.version + " · 结构图", {
      wide: true
    });
    const zoom = select([
      ["100", "适应宽度"],
      ["150", "放大 150%"],
      ["200", "放大 200%"],
      ["300", "放大 300%"]
    ], "100", "结构图缩放");
    const img = el("img", {
      src: url,
      alt: m.name + " 模型结构图"
    });
    zoom.onchange = () => {
      img.style.width = zoom.value + "%";
    };
    d.body.append(field("缩放", zoom), el("div", {
      class: "graph-viewport enlarged"
    }, img));
  }
  return panel(el("div", {
    class: "between"
  }, el("h2", {}, "模型结构图"), button("展开结构图", expanded, "quiet")), el("div", {
    class: "graph-viewport"
  }, el("img", {
    src: url,
    alt: m.name + " " + m.version + " 模型结构图"
  })));
}

function resultPane(result, source = "") {
  return el("div", {
      class: "stack"
    }, result && Number.isFinite(result.elapsed_ms) ? caption(source + " · 推理耗时 " + Number(result
      .elapsed_ms
      .toFixed(3)) + " ms") : null,
    el("div", {
      class: "cols"
    }, tensorPanel("原始输入", result?.inputs), tensorPanel("原始输出", result?.outputs)));
}

export async function debug(ctx) {
  const [models, runs] = await Promise.all([ctx.get("/api/models"), ctx.get("/api/deployments")]);
  const mode = ctx.mode || "legacy";
  const page = mode === "dataset" ? "数据集测试" : mode === "monitor" ? "推理监控" : "模型调试";
  const route = mode === "legacy" ? "debug" : mode;
  const root = el("div", {class: "content"});
  if (!models.length) {
    root.append(head(page), empty("先选择一个模型版本", "导入并部署模型后，即可对实际输入和输出进行调试。", button("打开模型仓库", () => ctx
      .go("models"), "primary"), "debug"));
    return root;
  }
  const m = models.find(x => sameId(x.id, ctx.params.get("model"))) || models[0];
  const available = runs.filter(r => sameId(r.model_id, m.id));
  const run = available.find(r => sameId(r.id, ctx.params.get("deployment"))) || available.find(r => r
    .status === "running") || available[0];
  const pick = select(models.map(x => [x.id, x.name + " " + x.version]), m.id, "调试模型");
  pick.onchange = () => ctx.go(route, {
    model: pick.value
  });
  const controls = row(identity(m, true), pick);
  if (available.length > 1) {
    const chosen = select(available.map(r => [r.id, backendLabel(r.active_backend || r.backend) +
      " · " + statusName(r.status) + " · " + String(r.id).slice(0, 8)
    ]), run.id, "部署实例");
    chosen.onchange = () => ctx.go(route, {
      model: m.id,
      deployment: chosen.value
    });
    controls.append(chosen);
  }
  if (run) controls.append(badge(backendLabel(run.active_backend || run.backend)), badge(statusName(run
    .status), run.status === "running" ? "live" : ""));
  if (!run) controls.append(button("部署模型", () => deploymentDialog(ctx, m), "primary"));
  else if (["stopped", "failed"].includes(run.status)) controls.append(button("启动实例", () =>
    deploymentDialog(ctx, m, run), "primary"));
  const inputs = (m.backend_io?.[run?.active_backend || run?.backend] || m.io)?.inputs || [];
  const targetSpec = inputs.map(tensor => tensor.name + " · " + tensor.dtype + " " + shapeText(tensor.shape)).join("　/　");
  const file = el("input", {
    type: "file",
    name: "file",
    accept: ".npy,.npz",
    required: true
  });
  const submit = el("button", {
    type: "submit",
    class: "primary",
    disabled: run?.status !== "running"
  }, "运行单样本");
  const err = el("p", {
    class: "error",
    role: "alert"
  });
  const form = el("form", {class: "stack sample-form"},
    field(inputs.length > 1 ? "输入样本（以输入张量名为键的 .npz）" : "输入样本（.npy / .npz）", file),
    row(submit), err);
  const result = el("div", {class: "debug-results"}, resultPane());
  const summary = el("div",{class:"monitor-summary"});
  const history = panel(el("h2",{},"最近推理记录"),inferenceHistory(run?.id));
  function refreshSummary(){
    summary.replaceChildren(inferenceSummary(run?.id));
    history.replaceChildren(el("h2",{},"最近推理记录"),inferenceHistory(run?.id));
  }
  refreshSummary();

  let resultRevision = 0;

  function beginResult() {
    const revision = ++resultRevision;
    result.replaceChildren(resultPane());
    return (values, source) => {
      if (!ctx.signal.aborted && revision === resultRevision) result.replaceChildren(resultPane(
        values, source));
    };
  }
  submitForm(form, submit, err, async () => {
    if (!run) throw new Error("先部署并启动此模型。");
    const publish = beginResult();
    const sample = file.files[0];
    const data = new FormData();
    data.set("file", sample);
    const r = await ctx.write("/api/deployments/" + segment(run.id) + "/infer", "POST", data);
    recordInference(run.id, m, sample.name, r);
    refreshSummary();
    publish(r, "单样本 " + sample.name);
  });
  root.classList.add("debug-view");
  const samplePanel = panel(el("div", {class: "between"}, el("h2", {}, "单样本推理"), targetSpec && caption(targetSpec)), form);
  root.append(head(page, mode==="dataset"?"复用已启动实例，批量上传 NPY / NPZ 样本并下载报告。":mode==="monitor"?"选择部署实例，查看单样本耗时与原始输入输出。":null, controls));
  if(mode==="dataset"){
    root.append(el("div",{class:"dataset-layout"},datasetTest(ctx,run,beginResult),
      panel(el("h2",{},"模型与部署"),caption(m.name+" · "+m.version),badge(run?statusName(run.status):"未部署",run?.status==="running"?"live":""),caption(targetSpec||"尚无输入张量规格")),
      panel(el("h2",{},"测试配置"),caption("每批最多 1,000 个 .npy / .npz 样本，合计 256 MiB。多输入 NPZ 按张量名保存。"),caption("逐样本复用会话；精度评估 / mAP 需要任务专用后处理，待接入。"),button("单样本调试",()=>ctx.go("monitor",{model:m.id,deployment:run?.id}),"quiet"))),result);
  } else if(mode==="monitor"){
    root.append(summary,el("div",{class:"monitor-layout"},samplePanel,graphPanel(ctx,m)),result,history);
  } else {
    root.append(el("div",{class:"debug-tools"},graphPanel(ctx,m),samplePanel,datasetTest(ctx,run,beginResult)),result);
  }
  return root;
}
