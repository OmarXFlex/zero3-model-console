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
