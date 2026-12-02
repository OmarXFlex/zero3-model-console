import {
  jobStatus,
  segment
} from "../../api.js";
import {
  assetLink,
  badge,
  button,
  caption,
  dateText,
  el,
  row
} from "../../ui.js";

export async function loadConversions(ctx) {
  const [onnx, rknn] = await Promise.all([
    ctx.get("/api/jobs?kind=onnx"), ctx.get("/api/jobs?kind=rknn")
  ]);
  const records = [...onnx.filter(j => j.kind === "onnx"), ...rknn.filter(j => j.kind === "rknn")];
  return records.sort((a, b) => String(b.created || "").localeCompare(String(a.created || "")));
}

function getDownload(job) {
  return assetLink(job.download_url || "/api/jobs/" + segment(job.id) + "/download", "下载 " + job.kind
    .toUpperCase());
}

export function jobView(job, next) {
  const block = el("div", {
    class: "job"
  });
  const ok = job.status === "succeeded",
    bad = job.status === "failed";
  block.append(el("div", {
      class: "between"
    }, el("strong", {}, (job.name || "模型") + " " + (job.version || "")), badge(jobStatus(job.status),
      ok ? "live" : bad ? "bad" : "")),
    caption(job.kind.toUpperCase() + (job.created ? " · " + dateText(job.created) : "")));
  if (job.error) block.append(el("div", {
    class: "error"
  }, job.error));
  if (ok) {
    const actions = row(getDownload(job));
    if (job.kind === "onnx") actions.append(button("用于第二步", () => next(job), "quiet"));
    block.append(actions);
  }
  return block;
}
