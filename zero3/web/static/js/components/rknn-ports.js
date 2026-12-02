import { caption, el, field, select } from "../ui.js";

const example = {
  inputs: [{ name: "features", dtype: "float32", shape: [1, 4] }],
  outputs: [{ name: "scores", dtype: "float32", shape: [1, 3] }]
};

function portSummary(ports) {
  return ports.map(port => {
    const dims = Array.isArray(port.shape) ? "[" + port.shape.map(dim => dim ?? "?").join(", ") + "]" : "维数未知";
    return port.name + " · " + port.dtype + " " + dims;
  }).join("　/　");
}

export function rknnPortEditor() {
  const intro = caption("");
  const source = select([
    ["inherit", "沿用同版本 ONNX 的端口"],
    ["manual", "单独设置 RKNN 端口"]
  ], "inherit", "RKNN 端口来源");
  const sourceField = field("端口来源", source);
  const io = el("textarea", {
    name: "io",
    rows: 7,
    spellcheck: "false",
    placeholder: JSON.stringify(example, null, 2)
  });
  const manual = el("details", {},
    el("summary", {}, "填写 RKNN 端口 JSON"),
    field("RKNN 端口 JSON", io,
      "按编译后的顺序填写 inputs 和 outputs。量化后的数据类型或图像轴顺序发生变化时，按 RKNN 产物填写 dtype、shape 和所需的输入 layout。"));
  const preview = el("details", {}, el("summary", {}, "查看可沿用的 ONNX 端口"));
  const definitions = el("div", { class: "stack" });
  preview.append(definitions);
  const node = el("section", { class: "stack" },
    el("h3", {}, "RKNN 输入输出规范"), intro, sourceField, preview, manual);
  let signature = null;
  let versionId;
  let manualEdited = false;
  let previousWeight = null;
  let currentBackend = "cpu";

  function paint(openManual = false) {
    const inheriting = signature && source.value === "inherit";
    sourceField.hidden = !signature;
    preview.hidden = !inheriting;
    manual.hidden = Boolean(inheriting);
    if (openManual && !inheriting) manual.open = true;
  }

  io.addEventListener("input", () => { manualEdited = true; });
  source.addEventListener("change", () => {
    if (source.value === "manual" && signature && !io.value.trim()) {
      io.value = JSON.stringify(signature, null, 2);
    }
    paint(true);
  });

  function update(backend, match, weight, editingMedia) {
    const cpu = match?.backends?.includes("cpu")
      ? (match.backend_io?.cpu || match.io)
      : null;
    const changed = versionId !== match?.id;
    const hasNewWeight = Boolean(weight) && weight !== previousWeight;
    versionId = match?.id;
    previousWeight = weight;
    currentBackend = backend;
    signature = cpu?.inputs && cpu?.outputs ? cpu : null;
    node.hidden = backend !== "npu" || (editingMedia && !weight);
    if (changed) {
      if (!manualEdited) io.value = "";
      source.value = manualEdited && io.value.trim() ? "manual" : "inherit";
      manual.open = false;
    }
    if (signature) {
      intro.textContent = "已匹配 " + match.name + " " + match.version +
        " 的 ONNX 端口。文件按这些名称绑定输入并校验类型、形状，返回值按输出端口命名。";
      definitions.replaceChildren(
        caption("输入　" + (portSummary(signature.inputs) || "无")),
        caption("输出　" + portSummary(signature.outputs))
      );
    } else {
      intro.textContent = "独立导入 RKNN 时需要端口名、数据类型和形状，用于匹配输入文件和标识输出张量。同名同版本已有 ONNX 时可以沿用其接口。";
    }
    paint(hasNewWeight);
  }

  function apply(payload) {
    if (currentBackend !== "npu" || (signature && source.value === "inherit")) return;
    const text = io.value.trim();
    if (!text) {
      manual.open = true;
      io.focus();
      throw new Error("独立导入或覆盖 RKNN 接口时，请填写此文件对应的端口 JSON。");
    }
    let spec;
    try { spec = JSON.parse(text); }
    catch { throw new Error("RKNN 端口 JSON 格式有误。"); }
    if (!spec || !Array.isArray(spec.inputs) || !Array.isArray(spec.outputs)) {
      throw new Error("RKNN 端口 JSON 需要 inputs 和 outputs 两个数组。");
    }
    payload.append("io", JSON.stringify(spec));
  }

  return { node, update, apply };
}
