import {
  segment
} from "../api.js";
import {
  backends,
  button,
  caption,
  el,
  modal,
  modelTitle,
  submitForm,
  toast
} from "../ui.js";

export function deploymentDialog(ctx, model, instance = null) {
  const starting = !!instance;
  const d = modal(starting ? "启动部署实例" : "部署模型版本");
  const available = model.backends || [];
  const initial = available.includes(instance?.backend) ? instance.backend : available[0];
  let choices = backends(initial, available);
  const host = el("div", {}, choices.node),
    info = caption(starting ? "正在读取设备可用后端…" : "部署完成后，可在部署总览中启动实例。");
  const submit = el("button", {
    class: "primary",
    type: "submit",
    disabled: starting || !available.length
  }, starting ? "确认启动" : "确认部署");
  const form = el("form", {
    class: "stack"
  }, modelTitle(model, true), host, info, d.error, el("div", {
    class: "modal-foot"
  }, button("取消", d.close), submit));
  if (!available.includes("npu") && available.includes("cpu")) {
    form.insertBefore(button("从 ONNX 编译 RKNN", () => {
      d.close();
      ctx.go("conversion", {
        step: 2,
        model: model.id
      });
    }, "quiet"), d.error);
  }
  d.body.append(form);
  if (starting) {
    ctx.get("/api/device").then(device => {
      if (!d.dialog.open) return;
      const capabilities = Array.isArray(device.backends) ? device.backends : [];
      const allowed = device.online ? available.filter(k => capabilities.includes(k)) : [];
      const reasons = {};
      for (const key of available)
        if (!allowed.includes(key)) reasons[key] = device.online ? (key === "npu" ?
          "当前设备缺少可用的 NPU 运行库或驱动" : "当前设备缺少 CPU 推理运行库") : "设备离线";
      const preselected = allowed.includes(initial) ? initial : null;
      choices = backends(preselected, allowed, () => {
        submit.disabled = false;
      }, reasons);
      host.replaceChildren(choices.node);
      info.textContent = device.online ? (allowed.length ? "选定后端后，由目标设备加载模型。" : "目标设备尚无匹配的可用推理后端。") :
        "等待目标设备重新连接。";
      submit.disabled = !preselected;
    }).catch(error => {
      if (!ctx.signal.aborted && d.dialog.open) {
        info.textContent = "";
        d.error.textContent = error.message;
      }
    });
  }
  submitForm(form, submit, d.error, async () => {
    const backend = choices.value();
    if (!backend) throw new Error("请选择可用的推理后端。");
    if (starting) await ctx.write("/api/deployments/" + segment(instance.id) + "/start", "POST", {
      backend
    });
    else await ctx.write("/api/deployments", "POST", {
      model_id: model.id,
      backend
    });
    d.close();
    toast(starting ? "实例已启动" : "部署已创建");
    ctx.go("deployments");
  });
}
