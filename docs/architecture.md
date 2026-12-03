# ZERO 3W 模型部署台架构手册

板上常驻一个由 systemd 管理的 Web 服务。CPU、NPU 推理使用板端运行库，两步模型转换按需启动 Docker 容器。[离线 PDF](../output/pdf/zero3w-architecture.pdf)

## 1. 请求如何流转

```mermaid
flowchart TB
    UI["浏览器"] --> API["管理服务 · HTTP API"]
    API --> REG["模型仓库"]
    API --> DEP["部署实例"]
    API --> JOB["后台任务"]
    REG --> DB["SQLite 与文件目录"]
    DEP --> RUN["推理会话 · CPU 或 NPU"]
    JOB -->|用已启动的实例批测| DEP
    JOB --> IMG["转换容器 · 导出 ONNX / 编译 RKNN"]
```

**推理**由部署实例持有会话。CPU 加载 ONNX，RK3566 NPU 通过 Lite2 加载 RKNN。**转换**使用同一个镜像中的两套 Python 环境，每一步有独立的任务和下载文件。

## 2. 改动应该放在哪里

| 职责 | 代码入口 | 负责的工作 |
| --- | --- | --- |
| 页面与 HTTP | [页面](../zero3/web/static/js/pages)、[API](../zero3/web/api.py) | 页面收集输入，API 验证请求并调用业务模块。 |
| 模型与存储 | [模型仓库](../zero3/web/registry.py)、[存储](../zero3/web/storage.py) | 管理版本、后端文件和张量声明，记录元数据与日志。 |
| 部署与推理 | [实例](../zero3/web/deployments.py)、[目标设备](../zero3/web/target.py)、[运行时](../zero3/web/edge_runtime) | 实例管理启停，目标设备执行调用，运行时匹配张量并推理。 |
| 批测与转换 | [调度](../zero3/web/tasks.py)、[批测](../zero3/web/dataset_jobs.py)、[转换](../zero3/web/conversion) | 调度器跟踪状态，批测逐样本出报告，转换器发布产物。 |

## 3. 数据存在哪里

- `/opt/zero3-model-console/current` 指向当前程序版本。`/etc/zero3-model-console.env` 保存登录密码和目录配置。
- `/var/lib/zero3-model-console/state/` 保存业务数据。其中 `state.sqlite3` 存版本、实例、任务和日志，`objects/` 存模型及图片，`jobs/` 存转换文件和报告。
- 每个模型版本最多一个部署实例。批测期间实例保持运行，同一时刻执行一个转换容器。服务重启后，中断任务会记录为失败，可重新提交。

## 4. 如何验证

用配套示例检查 CPU 输出，分别下载 ONNX 和 RKNN，再在 ZERO 3W 上运行 NPU 数值自检。自动验收覆盖原生 ARM64、x86_64 和指定 B1 用户空间，板载 NPU 的运行结果由真板验证。[验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/workflows/verify.yml) · [真板自检](../README.md#启用-rk3566-npu)
