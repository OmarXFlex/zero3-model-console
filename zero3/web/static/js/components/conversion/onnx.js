import { submitJob } from "../../job-upload.js";
import {
  assetLink,
  button,
  el,
  field,
  panel,
  row,
  submitForm
} from "../../ui.js";
import { parameterEditor } from "./parameters.js";

const template = "/api/template/model.py";
const draft = {
  name: "",
  version: "v1.0",
  source: "",
  config: "{}"
};

function textInput(label, key, hint) {
  const input = el("input", {
    name: key,
    required: true,
    value: draft[key],
    placeholder: hint,
    autocomplete: "off"
  });
  input.oninput = () => {
    draft[key] = input.value;
  };
  return {
    input,
    node: field(label, input)
  };
}

export function onnxForm(ctx, onQueued) {
  const first = panel();
  const a = textInput("模型名称", "name", "例如 表面分类"),
    v = textInput("版本", "version", "v1.0");
  const editor = el("textarea", {
    name: "source",
    class: "code-edit",
    required: true,
    spellcheck: "false",
    placeholder: "在此粘贴完整的 model.py",
    value: draft.source
  });
  editor.oninput = () => {
    draft.source = editor.value;
  };
  const weights = el("input", {
    type: "file",
    name: "weights",
    accept: ".pth,.pt"
  });
  weights.required = true;
  const sample = el("input", {
    type: "file",
    name: "sample",
    accept: ".npz"
  });
  const config = parameterEditor(draft.config, text => { draft.config = text; });
  const err1 = el("p", {
      class: "error",
      role: "alert"
    }),
    progress1 = el("div", {
      "aria-live": "polite"
    });
  const fill = button("载入模板", async () => {
    if (editor.value.trim() && !window.confirm("使用模板替换编辑框中的代码？")) return;
    fill.disabled = true;
    try {
      const resp = await fetch(template, {
        signal: ctx.signal
      });
      if (!resp.ok) throw new Error("模板读取失败。");
      editor.value = await resp.text();
      draft.source = editor.value;
      editor.focus();
      err1.textContent = "";
    } catch (e) {
      if (!ctx.signal.aborted) err1.textContent = e.message;
    } finally {
      fill.disabled = false;
    }
  });
  const docs = el("details", {}, el("summary", {}, "model.py 规范"), el("ul", {
        class: "section-list"
      },
      el("li", {}, el("code", {}, "build_model(config)"), " 返回模型实例。模型的参数及持久缓冲区须与 state_dict 中的键名和形状匹配。"),
      el("li", {}, el("code", {}, "example_inputs(config)"), " 返回名称到示例张量的字典，键的顺序对应 forward 的位置参数。"),
      el("li", {}, el("code", {}, "OUTPUT_NAMES"), " 按 forward 返回的张量顺序声明输出名。")));
  const advanced = el("details", {}, el("summary", {}, "构造参数与示例输入（可选）"), el("div", {
      class: "stack"
    },
    el("p", { class: "caption" }, "构造参数传给 build_model(config) 和 example_inputs(config)。留空即沿用代码中的默认值。"),
    config.node,
    field("示例输入 .npz（可选）", sample,
      "默认使用 example_inputs(config) 生成的张量。上传 .npz 会替换本次导出的示例数值，文件须包含全部同名输入。")));
  const submit1 = el("button", {
    type: "submit",
    class: "primary"
  }, "导出 ONNX");
  const form1 = el("form", {
    class: "stack"
  }, el("div", {
    class: "cols"
  }, a.node, v.node), field("粘贴 model.py 代码", editor), row(docs, assetLink(template, "下载 model.py 模板"), fill),
    field("PyTorch 权重（state_dict · .pth / .pt）", weights), advanced, err1,
    el("div", { class: "row form-actions" }, submit1), progress1);
  first.append(el("h2", {}, "第一步　导出 ONNX 模型"), form1);
  submitForm(form1, submit1, err1, async () => {
    let parsed;
    try { parsed = config.value(); }
    catch (error) { advanced.open = true; throw error; }
    if (!editor.value.trim()) throw new Error("请粘贴完整的 model.py 代码。");
    const data = new FormData();
    data.set("name", a.input.value.trim());
    data.set("version", v.input.value.trim());
    data.set("source", editor.value);
    data.set("weights", weights.files[0]);
    data.set("config", JSON.stringify(parsed));
    if (sample.files[0]) data.set("sample", sample.files[0]);
    const job = await submitJob(ctx, "onnx", "/api/conversions/onnx", data);
    onQueued(job, a.input.value, v.input.value);
  });
  return {
    node: first,
    progress: progress1
  };
}
