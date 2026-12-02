import { badge, button, caption, el } from "../../ui.js";

// Keep editing and downloads available while the engine or images are offline.
export function conversionAvailability(ctx, forms) {
  const indicators = Object.entries(forms).map(([stage, form]) => {
    const status = el("div", {class: "conversion-status", role: "status"});
    const title = form.querySelector("h2");
    const heading = el("div", {class: "stage-heading"});
    title.replaceWith(heading);
    heading.append(title, status);
    const submit = form.querySelector("button[type=submit]");
    const editor = submit.form;
    editor.id = "convert-" + stage;
    submit.setAttribute("form", editor.id);
    const footer = submit.parentElement;
    const gate = el("fieldset", {class: "conversion-submit"});
    submit.replaceWith(gate);
    gate.append(submit);
    editor.after(footer);
    return {stage, status, gate};
  });

  const check = button("检查转换环境", refresh, "", "refresh");
  async function refresh() {
    check.disabled = true;
    for (const {status, gate} of indicators) {
      gate.disabled = true;
      status.replaceChildren(badge("正在检查"));
    }
    try {
      const env = await ctx.get("/api/conversions/environment");
      for (const {stage, status, gate} of indicators) {
        const state = env.stages?.[stage];
        gate.disabled = !state?.ready;
        if (state?.ready) status.replaceChildren(badge("转换就绪", "live"));
        else status.replaceChildren(el("details", {}, el("summary", {class: "chip bad"}, "转换未就绪"),
          caption(state?.reason || "未获取到此步骤的转换环境信息。")));
      }
    } catch (error) {
      if (!ctx.signal.aborted) {
        for (const {status} of indicators) status.replaceChildren(badge("检查失败", "bad"), caption(error.message));
      }
    } finally {
      check.disabled = false;
    }
  }
  void refresh();
  return check;
}
