import {
  button,
  caption,
  dateText,
  el,
  empty,
  field,
  head,
  panel,
  row,
  select
} from "../ui.js";
const stages = {
  import: "模型导入",
  deploy: "部署",
  inference: "推理",
  debug: "调试",
  dataset: "数据集测试",
  conversion: "模型转换",
  delete: "删除",
  system: "系统"
};
const levels = {
  INFO: "信息",
  ERROR: "错误",
  WARNING: "警告"
};
export async function logs(ctx) {
  const q = new URLSearchParams();
  for (const k of ["model_id", "stage", "level", "q"]) {
    if (ctx.params.get(k)) q.set(k, ctx.params.get(k));
  }
  const [records, models] = await Promise.all([ctx.get("/api/logs" + (q.size ? "?" + q : "")), ctx.get(
    "/api/models")]);
  const known = new Map(models.map(m => [String(m.id), m.name + " " + m.version]));
  for (const r of records)
    if (r.model_id != null && !known.has(String(r.model_id))) known.set(String(r.model_id), (r.name ||
      "模型") + " " + (r.version || ""));
  const active = q.get("model_id");
  if (active && !known.has(active)) known.set(active, "模型 " + active);
  const model = select([
    ["", "全部模型"], ...known
  ], q.get("model_id") || "", "筛选模型");
  const stage = select([
    ["", "全部环节"], ...Object.entries(stages)
  ], q.get("stage") || "", "筛选环节");
  const level = select([
    ["", "全部级别"], ...Object.entries(levels)
  ], q.get("level") || "", "筛选级别");
  const search = el("input", {
    type: "search",
    value: q.get("q") || "",
    placeholder: "错误内容或关键词"
  });
  const form = el("form", {
    class: "filters"
  }, field("模型", model), field("环节", stage), field("级别", level), field("关键词", search), el(
    "button", {
      type: "submit",
      class: "primary"
    }, "查询"));
  form.onsubmit = e => {
    e.preventDefault();
    ctx.go("logs", {
      model_id: model.value,
      stage: stage.value,
      level: level.value,
      q: search.value.trim()
    });
  };
  const root = el("div", {
    class: "content"
  }, head("日志管理", "按模型查看部署、推理、调试和转换事件。", button("刷新", ctx.refresh, "", "refresh")), panel(form));
  if (!records.length) {
    root.append(empty("没有匹配的日志", "调整筛选条件，或在执行模型操作后刷新日志。", null, "logs"));
    return root;
  }
  const tbody = el("tbody");
  for (const r of records) {
    tbody.append(el("tr", {}, el("td", {}, dateText(r.created)), el("td", {}, [r.name, r.version]
      .filter(Boolean).join(" ") || "系统"), el("td", {}, stages[r.stage] || r.stage), el("td", {
      class: r.level === "ERROR" ? "errorspan" : ""
    }, levels[r.level] || r.level), el("td", {}, el("pre", {}, r.message))));
  }
  root.append(panel(caption("显示 " + records.length + " 条记录"), el("div", {
    class: "scroll-table"
  }, el("table", {}, el("thead", {}, el("tr", {}, ["时间", "模型版本", "环节", "级别", "事件详情"].map(v =>
    el("th", {}, v)))), tbody))));
  return root;
}
