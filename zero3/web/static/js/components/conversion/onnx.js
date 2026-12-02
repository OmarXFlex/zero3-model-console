import {
  assetLink,
  button,
  el,
  field,
  panel,
  row,
  submitForm
} from "../../ui.js";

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
  const config = el("textarea", {
    name: "config",
    rows: 3,
    spellcheck: "false",
    value: draft.config
  });
  config.oninput = () => {
    draft.config = config.value;
  };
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
  const docs = el("div", {
      class: "stack"
    }, el("h3", {}, "model.py 规范"), el("ul", {
        class: "section-list"
      },
      el("li", {}, el("code", {}, "build_model(config)"), " 返回模型实例，参数名与权重文件匹配。"),
      el("li", {}, el("code", {}, "example_inputs(config)"), " 返回名称到示例张量的字典，键的顺序对应 forward 的位置参数。"),
      el("li", {}, el("code", {}, "OUTPUT_NAMES"), " 按 forward 返回的张量顺序声明输出名。")),
    row(assetLink(template, "下载 model.py 模板"), fill));
  const advanced = el("details", {}, el("summary", {}, "高级选项（可选） · 构造参数与示例输入"), el("div", {
      class: "stack"
    },
    field("构造参数 JSON（可选）", config,
      "此对象传给 build_model(config) 和 example_inputs(config)。保留 {} 即使用 model.py 中的默认参数。只有代码读取的参数才会生效。"),
    field("示例输入 .npz（可选）", sample,
      "默认使用 example_inputs(config) 生成的张量。上传 .npz 会替换本次导出的示例数值，文件须包含全部同名输入。")));
  const submit1 = el("button", {
    type: "submit",
    class: "primary"
  }, "转换为 ONNX");
  const form1 = el("form", {
    class: "stack"
  }, el("div", {
    class: "cols"
  }, a.node, v.node), docs, field("粘贴 model.py 代码", editor), field("原始权重", weights,
    "支持 PyTorch state_dict 的 .pth 或 .pt 文件。"), advanced, err1, row(submit1), progress1);
  first.append(el("h2", {}, "第一步　PyTorch 转 ONNX"), form1);
  submitForm(form1, submit1, err1, async () => {
    let parsed;
    try {
      parsed = JSON.parse(config.value.trim() || "{}");
    } catch {
      throw new Error("构造参数需为有效的 JSON 对象。");
    }
    if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") throw new Error(
      "构造参数需为 JSON 对象。");
    if (!editor.value.trim()) throw new Error("请粘贴完整的 model.py 代码。");
    const data = new FormData();
    data.set("name", a.input.value.trim());
    data.set("version", v.input.value.trim());
    data.set("source", editor.value);
    data.set("weights", weights.files[0]);
    data.set("config", JSON.stringify(parsed));
    if (sample.files[0]) data.set("sample", sample.files[0]);
    const job = await ctx.write("/api/conversions/onnx", "POST", data);
    onQueued(job, a.input.value, v.input.value);
  });
  return {
    node: first,
    progress: progress1
  };
}
