import { segment } from "../api.js";
import { button, caption, dateText, el, row } from "../ui.js";

export function retentionControl(ctx, job, changed) {
  if (job.expired) return caption("文件已到期清理");
  const group = el("div", {class: "stack"});
  function render() {
    const kept = Boolean(job.pinned) || job.expires_at == null;
    const label = kept ? "长期保留" : "保留至 " + dateText(job.expires_at);
    const error = el("span", {class: "error", role: "alert"});
    const toggle = button(kept ? "恢复定期清理" : "长期保留", async () => {
      toggle.disabled = true;
      try {
        const updated = await ctx.write("/api/jobs/" + segment(job.id) + "/retention", "PATCH", {pinned: !kept});
        Object.assign(job, updated);
        if (changed) changed();
        else render();
      } catch (e) {
        error.textContent = e.message;
        toggle.disabled = false;
      }
    }, "quiet");
    group.replaceChildren(row(caption(label), toggle), error);
  }
  render();
  return group;
}
