import {
  segment
} from "../api.js";
import {
  badge,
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
  importModel
} from "../components/import-model.js";
import {
  deploymentDialog
} from "../components/deploy.js";
export async function library(ctx) {
  const models = await ctx.get("/api/models");
  const action = button("导入模型", () => importModel(ctx, null, models), "primary", "plus");
  const count = models.reduce((n, m) => n + (m.backends?.length || 0), 0);
  const root = el("div", {}, head("模型仓库", models.length + " 个模型版本 · " + count + " 个模型文件", action));
  if (!models.length) {
    root.append(empty("仓库尚无模型版本", "导入 ONNX 或 RKNN 文件即可部署。已有 PyTorch 权重时，可以先导出 ONNX。", button("打开模型转换",
      () => ctx.go("conversion"), "quiet", "conversion")));
    return root;
  }
  const grid = el("div", {
    class: "grid"
  });
  for (const m of models) {
    const del = button("删除", () => confirmAction("删除模型版本", "将删除 " + m.name + " " + m.version +
      " 的模型文件和版本资料。有部署引用时，请先在部署总览移除对应实例。", "删除版本", async () => {
        await ctx.write("/api/models/" + segment(m.id), "DELETE");
        toast("模型版本已删除");
        ctx.refresh();
      }), "danger", "trash");
    grid.append(el("article", {
        class: "model-card"
      }, modelTitle(m), row(...m.backends.map(k => badge(k === "cpu" ? "ONNX · CPU" : "RKNN · NPU"))),
      el("div", {
        class: "actions"
      }, button("部署", () => deploymentDialog(ctx, m)), button("调试", () => ctx.go("debug", {
        model: m.id
      }), "quiet"), button("管理文件", () => importModel(ctx, m), "quiet"), del)));
  }
  root.append(grid);
  return root;
}
