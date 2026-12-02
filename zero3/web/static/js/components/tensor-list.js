import { button, caption, el, field, select } from "../ui.js";
import { dtypes, shapeText } from "./tensor-spec.js";
import { shapeEditor } from "./tensor-shape.js";

export function tensorList(label, isInput) {
  const entries = [];
  const list = el("div", { class: "ce-list" });
  const notify = () => list.dispatchEvent(new Event("input", { bubbles: true }));
  function arrange() {
    list.replaceChildren(...entries.map(entry => entry.node));
    entries.forEach((entry, i) => entry.position(i, entries.length));
  }

  function add(spec) {
    const name = el("input", { value: spec.name || "", placeholder: isInput ? "例如 iq" : "例如 logits", spellcheck: "false" });
    const types = [...new Set([...dtypes, spec.dtype || "float32"])];
    const dtype = select(types.map(t => [t, t]), spec.dtype || "float32", "数据类型");
    const shape = shapeEditor(spec.shape);
    const layout = select([["", "推理默认"], ["nchw", "NCHW · 通道在前"], ["nhwc", "NHWC · 通道在后"]],
      spec.layout?.toLowerCase() || "", "输入张量布局");
    const index = el("span", { class: "tensor-index" });
    const title = el("strong");
    const meta = el("code");
    const summary = el("summary", {}, index, title, meta);
    const move = step => {
      const from = entries.indexOf(entry);
      const to = from + step;
      if (to < 0 || to >= entries.length) return;
      entries.splice(from, 1);
      entries.splice(to, 0, entry);
      arrange();
      summary.focus();
      notify();
    };
    const up = button("上移", () => move(-1), "quiet");
    const down = button("下移", () => move(1), "quiet");
    const remove = button("移除张量", () => {
      entries.splice(entries.indexOf(entry), 1);
      arrange();
      plus.focus();
      notify();
    }, "quiet");
    const node = el("details", { class: "tensor-card" }, summary, el("div", { class: "tensor-card-body" },
      el("div", { class: "cols" }, field("张量名称", name), field("数据类型（dtype）", dtype)),
      shape.node, isInput && field("输入布局（layout）", layout),
      el("div", { class: "tensor-actions" }, up, down, remove)));
    node.open = !spec.name;
    function summaryText() {
      title.textContent = name.value || "未命名" + label;
      let dimensions = "形状待填写";
      try { dimensions = shapeText(shape.read()); } catch { /* The user is still editing an axis. */ }
      meta.textContent = dtype.value + " " + dimensions;
    }
    node.addEventListener("input", summaryText);
    summaryText();
    const entry = {
      node, focus: () => name.focus(),
      position(i, count) {
        index.textContent = "#" + i;
        node.setAttribute("aria-label", label + " " + i);
        up.disabled = i === 0;
        down.disabled = i === count - 1;
      },
      read() {
        const value = { ...spec, name: name.value, dtype: dtype.value, shape: shape.read() };
        if (isInput && layout.value) value.layout = layout.value;
        else if (isInput) delete value.layout;
        return value;
      }
    };
    entries.push(entry);
    return entry;
  }
  const plus = button("添加" + label, () => {
    const entry = add({});
    arrange();
    entry.focus();
    notify();
  }, "quiet", "plus");
  return {
    node: el("section", { class: "tensor-group" }, el("div", { class: "between" }, el("h4", {}, label), plus), list),
    write(values) {
      entries.length = 0;
      values.forEach(add);
      arrange();
    },
    read() {
      return entries.map((entry, i) => {
        try { return entry.read(); }
        catch (error) { throw new Error(label + " #" + i + " · " + error.message); }
      });
    }
  };
}

export function tensorSummary(label, tensors) {
  return el("section", { class: "tensor-summary" }, el("h4", {}, label),
    tensors.length ? el("ol", { start: 0 }, tensors.map((spec, i) => el("li", {},
      el("span", { class: "tensor-index", "aria-label": "索引 " + i }, "#" + i),
      el("strong", {}, spec.name), el("code", {}, spec.dtype + " " + shapeText(spec.shape)),
      spec.layout && el("span", {}, spec.layout.toUpperCase())))) : caption("无" + label));
}
