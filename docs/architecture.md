# 系统架构

ZERO 3W 上的 Web 服务由 systemd 管理。每个模型版本最多有一个部署实例。[下载单页 PDF](../output/pdf/zero3w-architecture.pdf)

## 请求如何执行

```mermaid
flowchart TD
    web["浏览器"] --> api["管理服务 · Flask"]
    api -->|单样本推理| run["部署实例"]
    api -->|批测或转换| jobs["后台任务"]
    jobs -->|逐样本推理| run
    run --> runtime["CPU · ONNX Runtime<br/>NPU · RKNN Lite2"]
    jobs -->|转换| image["Docker 镜像<br/>PyTorch → ONNX → RKNN"]
```

批测复用已启动的会话，模型只需加载一次。ONNX 导出和 RKNN 编译共用镜像，各用独立的 Python 环境。

<details>
<summary>任务容量与文件保留</summary>

网页先预约名额和磁盘，再上传文件。默认最多受理 4 个任务（含上传、排队和运行），同时执行 2 个，其中转换最多 1 个，每个实例最多 1 批。旧接口在解析上传表单前检查同一份配额。

新产物和批测报告默认保留 7 天。下载旁可选择「长期保留」。下载或第二步编译正在使用的文件会延后清理，升级前的历史文件继续保留。

可在板上的 `/etc/zero3-model-console.env` 设置以下值，再执行 `sudo systemctl restart zero3-model-console`。

| 设置 | 默认值 | 用途 |
| --- | --- | --- |
| `ZERO_WEB_MAX_JOBS` | 4 | 已受理任务总数 |
| `ZERO_WEB_MIN_FREE_MIB` | 512 | 任务数据盘为系统留出的空间 |
| `ZERO_WEB_JOB_KEEP_DAYS` | 7 | 新产物与报告的保留天数 |
| `ZERO_WEB_OUTPUT_MIN_MIB` | 64 | 单次转换输出预算的起点，随输入大小增加，最高约 2 GiB |

</details>

## 代码入口

| 要改什么 | 从这里开始 |
| --- | --- |
| 页面与 HTTP 接口 | [前端页面](../zero3/web/static/js/pages) · [api.py](../zero3/web/api.py) |
| 模型导入与版本 | [registry.py](../zero3/web/registry.py) |
| 实例启停与推理 | [deployments.py](../zero3/web/deployments.py) · [运行时](../zero3/web/edge_runtime) |
| 后台任务 | [调度](../zero3/web/tasks.py) · [批测](../zero3/web/dataset_jobs.py) · [转换](../zero3/web/conversion) |

## 数据存在哪里

默认目录为 `/var/lib/zero3-model-console/state/`。

| `state.sqlite3` | `objects/` | `jobs/` |
| --- | --- | --- |
| 版本、实例、任务、日志 | 模型、图标、结构图 | 转换文件、批测报告 |

[安装与转换验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/runs/47006562853) · [分机部署命令](https://github.com/OmarXFlex/zero3-model-console/blob/v0.3.0/README.md#运行维护)
