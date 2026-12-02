import { button, el, field, select } from "../ui.js";
import { axisSize, axisText } from "./tensor-spec.js";

export function shapeEditor(shape) {
  const initial = shape === null ? "unknown" : shape?.length === 0 ? "scalar" : "axes";
  const kind = select([["axes", "按轴填写"], ["scalar", "标量 []"], ["unknown", "秩未知"]],
    initial, "形状表示");
  const axes = [];
  const group = el("div", { class: "tensor-axes" });

  function notify() {
    group.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function relabel() {
    axes.forEach(({ label, remove }, i) => {
      label.textContent = "轴 " + i;
      remove.setAttribute("aria-label", "移除轴 " + i);
      remove.disabled = axes.length === 1;
    });
  }
  function appendAxis(value) {
    const input = el("input", { value, placeholder: "长度或 ?", autocomplete: "off", spellcheck: "false" });
    const label = el("span");
    const remove = button("", () => {
      const index = axes.indexOf(axis);
      axes.splice(index, 1);
      cell.remove();
      relabel();
      axes[Math.min(index, axes.length - 1)].input.focus();
      notify();
    }, "quiet axis-remove", "x");
    const axis = { input, label, remove };
    const cell = el("div", { class: "tensor-axis" }, el("label", { class: "field" }, label, input), remove);
    axes.push(axis);
    group.append(cell);
    relabel();
    return input;
  }
  (shape?.length ? shape.map(axisText) : [""]).forEach(appendAxis);
  const plus = button("添加轴", () => { appendAxis("").focus(); notify(); }, "quiet", "plus");
  const values = el("div", { class: "tensor-dimensions" }, group, plus);
  values.hidden = initial !== "axes";
  kind.oninput = () => { values.hidden = kind.value !== "axes"; };
  const node = el("div", { class: "tensor-shape" }, field("形状（shape）", kind), values);
  return {
    node,
    read() {
      if (kind.value === "scalar") return [];
      if (kind.value === "unknown") return null;
      return axes.map(({ input }, i) => {
        try { return axisSize(input.value); }
        catch (error) { throw new Error("轴 " + i + " · " + error.message); }
      });
    }
  };
}
