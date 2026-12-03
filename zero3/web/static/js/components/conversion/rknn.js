import {
  sameId
} from "../../api.js";
import { submitJob } from "../../job-upload.js";
import {
  caption,
  dateText,
  el,
  field,
  panel,
  select,
  submitForm
} from "../../ui.js";

export function rknnForm(ctx, models, onQueued) {
  const second = panel();
  let jobs = [];
  const b = el("input", {
      required: true,
      placeholder: "模型名称"
    }),
    w = el("input", {
      required: true,
      value: "v1.0"
    });
  const source = select([
    ["job", "第一步生成的 ONNX"],
    ["library", "模型仓库中的 ONNX"],
    ["file", "上传本地 ONNX"]
  ], "job", "ONNX 来源");
  const jobsSelect = select([], null, "第一步转换结果");
  const libraryModels = models.filter(m => m.backends?.includes("cpu"));
  const modelSelect = select(libraryModels.map(m => [m.id, m.name + " " + m.version]), null, "仓库中的模型");
  const onnx = el("input", {
    type: "file",
    name: "onnx",
    accept: ".onnx"
  });
  const fields = {
    job: field("第一步转换结果", jobsSelect),
    library: field("仓库中的模型", modelSelect),
    file: field("本地 ONNX 文件", onnx)
  };
  const err2 = el("p", {
      class: "error",
      role: "alert"
    }),
    progress2 = el("div", {
      "aria-live": "polite"
    });
  const submit2 = el("button", {
    type: "submit",
    class: "primary"
  }, "编译为 RKNN");
  const form2 = el("form", {
    class: "stack"
  }, field("ONNX 来源", source), ...Object.values(fields), el("div", {
    class: "cols"
  }, field("模型名称", b), field("版本", w)), caption("目标芯片为 RK3566。"), err2,
    el("div", {class: "row form-actions"}, submit2), progress2);
  second.append(el("h2", {}, "第二步　编译 RKNN 模型"), form2);

  function defaults() {
    const m = source.value === "job" ? jobs.find(j => sameId(j.id, jobsSelect.value)) : source
      .value === "library" ? libraryModels.find(m => sameId(m.id, modelSelect.value)) : null;
    if (m) {
      b.value = m.name || "";
      w.value = m.version || "v1.0";
    }
  }

  function switchSource() {
    for (const [key, n] of Object.entries(fields)) n.hidden = source.value !== key;
    onnx.required = source.value === "file";
    defaults();
  }
  source.onchange = switchSource;
  jobsSelect.onchange = defaults;
  modelSelect.onchange = defaults;
  onnx.onchange = () => {
    if (onnx.files[0] && !b.value.trim()) b.value = onnx.files[0].name.replace(/\.onnx$/i, "");
  };

  function selectExport(job) {
    source.value = "job";
    jobsSelect.value = String(job.id);
    switchSource();
  }

  function setJobs(records) {
    jobs = records;
    const onnxJobs = jobs.filter(j => j.kind === "onnx" && j.download_url);
    const chosen = jobsSelect.value;
    jobsSelect.replaceChildren(...onnxJobs.map(j => el("option", {
      value: j.id
    }, (j.name || "模型") + " " + (j.version || "") + (j.created ? " · " + dateText(j.created) :
      ""))));
    if (!onnxJobs.length) jobsSelect.append(el("option", {
      value: ""
    }, "尚无成功的 ONNX 任务"));
    else if (onnxJobs.some(j => sameId(j.id, chosen))) jobsSelect.value = chosen;
  }
  submitForm(form2, submit2, err2, async () => {
    const data = new FormData();
    data.set("name", b.value.trim());
    data.set("version", w.value.trim());
    if (source.value === "job") {
      if (!jobsSelect.value) throw new Error("请先完成第一步，或选择已有 ONNX 文件。");
      data.set("source_job", jobsSelect.value);
    } else if (source.value === "library") {
      if (!modelSelect.value) throw new Error("请选择带有 ONNX 文件的模型版本。");
      data.set("model_id", modelSelect.value);
    } else {
      if (!onnx.files[0]) throw new Error("请选择 ONNX 文件。");
      data.set("onnx", onnx.files[0]);
    }
    const job = await submitJob(ctx, "rknn", "/api/conversions/rknn", data);
    onQueued(job, b.value, w.value);
  });

  function initialize(records) {
    setJobs(records);
    const selected = ctx.params.get("model");
    if (selected && libraryModels.some(m => sameId(m.id, selected))) {
      source.value = "library";
      modelSelect.value = selected;
    } else if (!jobs.some(j => j.kind === "onnx" && j.download_url)) {
      source.value = libraryModels.length ? "library" : "file";
    }
    switchSource();
  }
  return {
    node: second,
    progress: progress2,
    initialize,
    setJobs,
    selectExport
  };
}
