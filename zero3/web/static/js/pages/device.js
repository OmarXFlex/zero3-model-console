import {
  backendLabel,
  badge,
  button,
  caption,
  el,
  head,
  panel,
  row
} from "../ui.js";
export async function device(ctx) {
  const d = await ctx.get("/api/device");
  const pairs = [
    ["设备名称", d.name || "—"],
    ["目标平台", d.target || "—"],
    ["数据集根目录", d.dataset_root || "未配置"]
  ];
  const box = panel(el("div", {
    class: "between"
  }, el("h2", {}, "运行目标"), badge(d.online ? "在线" : "未连接", d.online ? "live" : "bad")));
  for (const [k, v] of pairs) box.append(el("div", {
    class: "entry"
  }, el("strong", {}, k), el("span", {
    class: "caption"
  }, v)));
  box.append(el("div", {
    class: "entry"
  }, el("strong", {}, "可用推理后端"), row(...(d.backends?.length ? d.backends.map(k => badge(
    backendLabel(k))) : [caption("设备尚未报告可用后端。")]))));
  if (d.error) box.append(el("p", {
    class: "error"
  }, d.error));
  return el("div", {
    class: "content"
  }, head("设备管理", "部署和调试使用此运行目标。", button("刷新状态", ctx.refresh, "", "refresh")), box);
}
