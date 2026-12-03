"""Run a dataset through a deployment and publish its streaming per-sample report."""

import json
import os
from time import perf_counter

from .config import ServiceError
from .job_capacity import REPORT_LIMIT


def evaluate_dataset(store, deployments, key, dep_id, model, samples):
    folder = store.jobs / key
    folder.mkdir()
    partial = folder / "samples.partial"
    result = {"total": 0, "passed": 0, "failed": 0, "samples": [], "preview": None}
    start = perf_counter()
    try:
        with partial.open("xb") as report:
            for index, (name, sample) in enumerate(samples, 1):
                result["total"] = index
                item = {"index": index, "name": name}
                try:
                    data = deployments.infer(dep_id, sample, model)
                    item["elapsed_ms"] = data["elapsed_ms"]
                    if result["preview"] is None:
                        result.update(preview=data, preview_name=name, preview_index=index)
                    result["passed"] += 1
                except Exception as exc:  # noqa: BLE001 - one sample must not abort the batch.
                    item["error"] = (str(exc) or type(exc).__name__)[:4000]
                    result["failed"] += 1
                    store.log(
                        "dataset",
                        "ERROR",
                        f"#{index} {name} · {item['error']}",
                        model,
                        dep_id,
                        key,
                    )
                line = (json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
                if report.tell() + len(line) > REPORT_LIMIT:
                    raise ServiceError("批测报告超过单任务空间预算，请分批测试。", 507)
                report.write(line)
                if len(result["samples"]) < 100:
                    result["samples"].append(item)
                if index == 1 or index % 10 == 0:
                    store.job_progress(key, index)
        if not result["total"]:
            raise ServiceError("数据集内没有 .npy 或 .npz 样本。")
        os.replace(partial, folder / "samples.jsonl")
    finally:
        partial.unlink(missing_ok=True)
    result.update(
        elapsed_ms=round((perf_counter() - start) * 1000, 3),
        samples_truncated=result["total"] > 100,
        report_url=f"/api/jobs/{key}/samples",
    )
    store.job_progress(key, result["total"])
    return result
