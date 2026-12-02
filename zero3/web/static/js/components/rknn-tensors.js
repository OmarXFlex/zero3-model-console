import { button, caption, el, field } from "../ui.js";
import { formJson } from "./form-json.js";
import { tensorList, tensorSummary } from "./tensor-list.js";
import { tensorSpec } from "./tensor-spec.js";

export function rknnTensorEditor(inspectReference) {
  const inputs = tensorList("输入张量", true);
  const outputs = tensorList("输出张量", false);
  let base;
  const blank = { inputs: [{}], outputs: [{}] };
  const editor = formJson({
    name: "io", label: "输入输出张量", initial: blank, validate: tensorSpec,
    visual: el("div", { class: "ce-visual" }, caption("按 RKNN 的张量索引排列。每个轴填一个长度，动态维可填 ? 或 batch 等符号。"),
      inputs.node, outputs.node),
    read: () => tensorSpec({ ...base, inputs: inputs.read(), outputs: outputs.read() }),
    write(spec) {
      base = spec;
      inputs.write(spec.inputs);
      outputs.write(spec.outputs);
    }
  });
  const source = el("input", { type: "file", accept: ".onnx", "aria-label": "源 ONNX 模型" });
  const sourceField = field("源 ONNX 模型", source);
  const text = caption("");
  text.setAttribute("role", "status");
  const error = el("p", { class: "error", role: "alert" });
  const preview = el("div", { class: "tensor-preview" });
  const edit = button("手动定义张量", () => {
    if (!draft) editor.reset(currentSpec() || blank);
    draft = true;
    manual = true;
    render();
  }, "quiet");
  const back = button("返回 ONNX 张量信息", () => { manual = false; render(); }, "quiet");
  const clear = button("清除源文件", () => {
    resetReference();
    render();
  }, "quiet");
  const pick = el("div", { class: "tensor-source" }, sourceField, clear);
  const other = button("选择其他源 ONNX", () => { pick.hidden = false; other.hidden = true; source.focus(); }, "quiet");
  const reference = el("div", { class: "stack" }, text, preview, error, pick, el("div", { class: "row" }, edit, other));
  const manualView = el("div", { class: "stack" }, back, editor.node);
  const node = el("section", { class: "tensor-editor stack", "aria-label": "模型输入与输出" },
    el("h3", {}, "模型输入与输出"), reference, manualView);
  let backend, matched, previousId, previousArtifact, reader, fileSpec, fileError, draft, manual;

  function currentSpec() {
    return source.files.length ? fileSpec : matched;
  }
  function resetReference() {
    reader?.abort();
    reader = null;
    source.value = "";
    fileSpec = null;
    fileError = "";
    draft = false;
    manual = false;
  }
  function render() {
    reference.hidden = Boolean(manual);
    manualView.hidden = !manual;
    const spec = currentSpec();
    const filename = source.files[0]?.name;
    const origin = filename || "同一模型版本的 ONNX";
    if (reader) text.textContent = "正在读取 " + filename + " 的张量信息…";
    else if (spec) text.textContent = "张量信息来自" + (filename ? " " : "") + origin + "。若 RKNN 编译或推理时的布局、类型、形状有变化，可手动调整。";
    else text.textContent = "选择编译这个 RKNN 时使用的源 ONNX，即可读取输入和输出张量。只有 RKNN 文件时，可手动定义。";
    error.textContent = fileError || "";
    clear.hidden = !filename;
    pick.hidden = Boolean(matched && !filename);
    other.hidden = !pick.hidden;
    clear.textContent = matched ? "使用同版本 ONNX" : "清除源文件";
    edit.textContent = draft ? "继续编辑张量" : (spec ? "调整张量" : "手动定义张量");
    edit.disabled = Boolean(reader);
    preview.hidden = !spec;
    preview.replaceChildren(...(spec ? [tensorSummary("输入张量", spec.inputs), tensorSummary("输出张量", spec.outputs)] : []));
  }
  source.onchange = async () => {
    reader?.abort();
    reader = null;
    fileSpec = null;
    fileError = "";
    draft = false;
    const file = source.files[0];
    if (!file) { render(); return; }
    if (!file.name.toLowerCase().endsWith(".onnx")) {
      fileError = "请选择 .onnx 模型文件。";
      render();
      return;
    }
    const controller = new AbortController();
    reader = controller;
    render();
    try {
      const result = await inspectReference(file, controller.signal);
      if (!controller.signal.aborted) fileSpec = tensorSpec(result);
    } catch (err) {
      if (!controller.signal.aborted) fileError = "读取失败 · " + err.message;
    } finally {
      if (reader === controller) { reader = null; render(); }
    }
  };
  return {
    node,
    dispose: () => reader?.abort(),
    update(selected, match, artifact) {
      if (selected !== backend || (previousId && previousId !== match?.id) ||
        (previousArtifact && previousArtifact !== artifact)) resetReference();
      backend = selected;
      previousId = match?.id;
      previousArtifact = artifact;
      const cpu = match?.backends?.includes("cpu") ? (match.backend_io?.cpu || match.io) : null;
      matched = cpu ? tensorSpec(cpu) : null;
      node.hidden = selected !== "npu" || Boolean(match?.backends?.includes("npu") && !artifact);
      render();
    },
    apply(data) {
      if (backend !== "npu") return;
      if (reader) throw new Error("正在读取源 ONNX，请在张量信息显示后导入。");
      if (fileError && !manual) throw new Error(fileError);
      const spec = manual ? editor.value() : currentSpec();
      if (!spec) throw new Error("请选择源 ONNX 或手动定义输入和输出张量。");
      data.set("io", JSON.stringify(spec));
    }
  };
}
