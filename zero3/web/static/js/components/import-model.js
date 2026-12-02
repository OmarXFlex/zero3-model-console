import {
  localURL,
  request,
  segment
} from "../api.js";
import {
  backends,
  button,
  caption,
  el,
  field,
  modal,
  submitForm,
  toast
} from "../ui.js";
import { rknnTensorEditor } from "./rknn-tensors.js";

function fileInput(name, accept) {
  return el("input", {
    type: "file",
    name,
    accept
  });
}

function visualUpload(name, label, accept, current, dlg) {
  const input = fileInput(name, accept),
    img = el("img", {
      class: name === "icon" ? "preview-icon" : "preview-graph",
      alt: label + "预览"
    });
  let url = "";
  if (current) img.src = current;
  else img.hidden = true;
  input.onchange = () => {
    if (url) URL.revokeObjectURL(url);
    url = "";
    if (input.files[0]) {
      url = URL.createObjectURL(input.files[0]);
      img.src = url;
      img.hidden = false;
    } else if (current) {
      img.src = current;
      img.hidden = false;
    } else img.hidden = true;
  };
  dlg.dispose(() => {
    if (url) URL.revokeObjectURL(url);
  });
  return el("div", {
    class: "field"
  }, field(label, input), img);
}
export function importModel(ctx, model = null, catalog = []) {
  const d = modal(model ? "管理模型文件" : "导入模型");
  const name = el("input", {
    name: "name",
    required: true,
    value: model?.name || "",
    readonly: !!model,
    placeholder: "例如 设备振动评分"
  });
  const version = el("input", {
    name: "version",
    required: true,
    value: model?.version || "v1.0",
    readonly: !!model
  });
  const artifact = fileInput("artifact", ".onnx");
  const label = el("span", {}, "ONNX 模型文件");
  const tensors = rknnTensorEditor((file, signal) => {
    const data = new FormData();
    data.set("onnx", file);
    data.set("name", name.value.trim());
    data.set("version", version.value.trim());
    return request("/api/models/inspect-onnx", { method: "POST", data, signal });
  });
  d.dispose(tensors.dispose);
  const matchVersion = () => model || catalog.find(item => item.name === name.value.trim() &&
    item.version === version.value.trim());
  const initial = model?.backends.includes("cpu") && !model.backends.includes("npu") ? "npu" : "cpu";

  function refreshTensors() {
    tensors.update(routes.value(), matchVersion(), artifact.files[0]);
  }

  function update(k) {
    artifact.accept = k === "cpu" ? ".onnx" : ".rknn";
    artifact.value = "";
    label.textContent = k === "cpu" ? "ONNX 模型文件" : "RKNN 编译模型 · RK3566";
    refreshTensors();
  }
  const routes = backends(initial, ["cpu", "npu"], update);
  update(initial);
  name.addEventListener("input", refreshTensors);
  version.addEventListener("input", refreshTensors);
  artifact.addEventListener("change", refreshTensors);
  const icon = visualUpload("icon", "模型图标", ".png,.jpg,.jpeg,.webp,.svg", localURL(model?.icon_url), d);
  const graph = visualUpload("graph", "模型结构图（SVG）", ".svg", localURL(model?.graph_url), d);
  const submit = el("button", {
    type: "submit",
    class: "primary"
  }, model ? "保存文件" : "导入模型");
  const form = el("form", {
      class: "stack"
    }, el("div", {
      class: "cols"
    }, field("模型名称", name), field("版本", version)), routes.node, el("label", {
      class: "field"
    }, label, artifact),
    tensors.node, el("div", {
      class: "cols"
    }, icon, graph), model && caption("只更新图标或结构图时可留空模型文件。"), d.error, el("div", {
      class: "modal-foot"
    }, button("取消", d.close), submit));
  d.body.append(form);
  submitForm(form, submit, d.error, async () => {
    const backend = routes.value(),
      modelFile = artifact.files[0],
      payload = new FormData();
    const modelName = name.value.trim(),
      ver = version.value.trim();
    if (!modelName || !ver) throw new Error("请填写模型名称和版本。");
    for (const kind of ["icon", "graph"]) {
      const selected = form.elements.namedItem(kind).files[0];
      if (selected) payload.append(kind, selected);
    }
    if (!modelFile) {
      const match = matchVersion();
      if (!match) throw new Error("请选择要导入的模型文件。");
      if (!payload.has("icon") && !payload.has("graph")) throw new Error("请选择要保存的模型文件、图标或结构图。");
      await ctx.write("/api/models/" + segment(match.id), "PATCH", payload);
    } else {
      const suffix = backend === "cpu" ? ".onnx" : ".rknn";
      if (!modelFile.name.toLowerCase().endsWith(suffix)) throw new Error("此入口需要 " + suffix +
        " 文件。");
      payload.append("backend", backend);
      payload.append("name", modelName);
      payload.append("version", ver);
      payload.append("artifact", modelFile);
      tensors.apply(payload);
      await ctx.write("/api/models", "POST", payload);
    }
    d.close();
    toast("已保存 " + modelName + " " + ver);
    ctx.refresh();
  });
}
