import { button, el, field, select } from "../ui.js";
import { dimensionLabel, dtypes, readDimensions } from "./port-spec.js";

function portRow(label, port, isInput, move, remove) {
  const heading = el("strong");
  const name = el("input", { value: port.name || "", placeholder: isInput ? "例如 image" : "例如 scores" });
  const options = [...new Set([...dtypes, port.dtype || "float32"])].map(v => [v, v]);
  const dtype = select(options, port.dtype || "float32", "数据类型");
  const initial = port.shape === null ? "unknown" : port.shape?.length === 0 ? "scalar" : "axes";
  const shape = select([["axes", "逐轴设置"], ["scalar", "标量"], ["unknown", "未知维数"]], initial, "形状");
  const dimensions = el("input", { value: port.shape?.map(dimensionLabel).join(", ") || "",
    placeholder: "例如 batch, 3, ?, ?" });
  const dimField = field("各轴长度", dimensions);
  dimField.hidden = initial !== "axes";
  shape.addEventListener("input", () => { dimField.hidden = shape.value !== "axes"; });
  const choices = [["", "运行时默认"], ["nchw", "NCHW"], ["nhwc", "NHWC"]];
  if (port.layout && !choices.some(([key]) => key === port.layout)) choices.push([port.layout, port.layout]);
  const layout = select(choices, port.layout || "", "输入布局");
  const up = button("上移", () => move(-1), "quiet");
  const down = button("下移", () => move(1), "quiet");
  const node = el("div", { class: "ce-port-row", role: "group" },
    el("div", { class: "ce-port-head" }, heading, el("div", { class: "ce-tools" }, up, down,
      button("删除" + label, remove, "quiet ce-remove"))),
    el("div", { class: "ce-port-fields" }, field("端口名", name), field("数据类型", dtype),
      field("形状", shape), dimField, isInput && field("输入布局", layout)));

  function reindex(index, length) {
    const title = label + " " + (index + 1);
    heading.textContent = title;
    node.setAttribute("aria-label", title);
    up.disabled = index === 0;
    down.disabled = index === length - 1;
  }

  function read() {
    let dimensionsValue = null;
    if (shape.value === "axes") dimensionsValue = readDimensions(dimensions.value);
    if (shape.value === "scalar") dimensionsValue = [];
    const value = { ...port, name: name.value, dtype: dtype.value, shape: dimensionsValue };
    if (isInput) {
      if (layout.value) value.layout = layout.value;
      else delete value.layout;
    }
    return value;
  }
  return { node, reindex, read, focus: () => name.focus() };
}

export function portList(key, label) {
  const rows = [];
  const list = el("div", { class: "ce-list" });
  function paint(notify) {
    list.replaceChildren(...rows.map(row => row.node));
    rows.forEach((row, i) => row.reindex(i, rows.length));
    if (notify) list.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function add(port) {
    const row = portRow(label, port, key === "inputs", step => {
      const from = rows.indexOf(row);
      const to = from + step;
      if (to < 0 || to >= rows.length) return;
      rows.splice(from, 1);
      rows.splice(to, 0, row);
      paint(true);
      row.focus();
    }, () => {
      rows.splice(rows.indexOf(row), 1);
      paint(true);
    });
    rows.push(row);
    return row;
  }
  const plus = button("添加" + label, () => {
    const row = add({});
    paint(true);
    row.focus();
  }, "quiet", "plus");
  const node = el("section", { class: "ce-port-list" }, el("div", { class: "ce-port-head" },
    el("h4", {}, label + "端口"), plus), list);
  return {
    node,
    read: () => rows.map((row, i) => {
      try { return row.read(); }
      catch (error) { throw new Error("第 " + (i + 1) + " 个" + label + "：" + error.message); }
    }),
    write(values) {
      rows.length = 0;
      values.forEach(add);
      paint(false);
    }
  };
}
