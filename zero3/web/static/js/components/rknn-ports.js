import { caption, el, field, select } from "../ui.js";
import { formJson } from "./form-json.js";
import { portList } from "./port-list.js";
import { dimensionLabel, portSpec } from "./port-spec.js";

function portSummary(ports) {
  const lines = ports.map(port => {
    const shape = port.shape === null ? "未知维数" : !port.shape.length ? "标量" :
      "[" + port.shape.map(dimensionLabel).join(", ") + "]";
    return port.name + " · " + port.dtype + " " + shape;
  });
  return lines.join("　/　") || "无";
}

export function rknnPortEditor() {
  const intro = caption("");
  const source = select([["inherit", "沿用同版本 ONNX 的端口"], ["manual", "单独设置 RKNN 端口"]],
    "inherit", "RKNN 端口来源");
  const sourceField = field("端口来源", source);
  const definitions = el("div", { class: "stack" });
  const preview = el("details", {}, el("summary", {}, "查看可沿用的 ONNX 端口"), definitions);
  const inputs = portList("inputs", "输入");
  const outputs = portList("outputs", "输出");
  const visual = el("div", { class: "ce-visual" }, caption("按 RKNN 编译时的端口顺序填写。各轴长度用逗号分隔，? 表示动态轴，batch 等名称表示共享维度。"),
    inputs.node, outputs.node);
  let base = {};
  let dirty = false;
  let signature = null;
  let versionId;
  let backend = "cpu";
  const empty = { inputs: [], outputs: [] };
  const editor = formJson({ name: "io", label: "RKNN 端口", visual, initial: empty, validate: portSpec,
    changed: () => { dirty = true; },
    read: () => portSpec({ ...base, inputs: inputs.read(), outputs: outputs.read() }),
    write(spec) {
      base = spec;
      inputs.write(spec.inputs);
      outputs.write(spec.outputs);
    }
  });
  function startBlank() {
    editor.reset(empty);
    inputs.write([{}]);
    outputs.write([{}]);
  }
  startBlank();
  const node = el("section", { class: "stack" }, el("h3", {}, "RKNN 输入输出规范"), intro, sourceField,
    preview, editor.node);

  function displaySource() {
    const inherit = signature && source.value === "inherit";
    sourceField.hidden = !signature;
    preview.hidden = !inherit;
    editor.node.hidden = Boolean(inherit);
  }
  source.addEventListener("change", () => {
    if (signature && source.value === "manual" && !dirty) editor.reset(signature);
    displaySource();
  });

  function update(selectedBackend, match, weight, editingMedia) {
    backend = selectedBackend;
    const cpu = match?.backends?.includes("cpu") ? (match.backend_io?.cpu || match.io) : null;
    signature = cpu?.inputs && cpu?.outputs ? cpu : null;
    node.hidden = backend !== "npu" || (editingMedia && !weight);
    if (versionId !== match?.id) {
      versionId = match?.id;
      source.value = dirty ? "manual" : "inherit";
      if (!dirty) {
        if (signature) editor.reset(signature);
        else startBlank();
      }
    }
    if (signature) {
      intro.textContent = "已匹配 " + match.name + " " + match.version +
        " 的 ONNX 端口。量化、布局或尺寸发生变化时，可单独设置 RKNN 端口。";
      definitions.replaceChildren(caption("输入　" + portSummary(signature.inputs)),
        caption("输出　" + portSummary(signature.outputs)));
    } else {
      intro.textContent = "填写 RKNN 实际接收和返回的端口。调试时将按名称匹配文件，再校验类型和形状。";
    }
    displaySource();
  }
  function apply(payload) {
    if (backend === "npu" && !(signature && source.value === "inherit")) {
      payload.append("io", JSON.stringify(editor.value()));
    }
  }
  return { node, update, apply };
}
