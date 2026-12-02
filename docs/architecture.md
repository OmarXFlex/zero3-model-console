# ZERO 3W 模型部署台架构手册

需要离线阅读时可打开已嵌入组件图和时序图的 [PDF 版](../output/pdf/zero3w-architecture.pdf)。

默认安装在一台 ZERO 3W 上。systemd 管理一个 Web 服务，推理会话由服务进程持有。转换请求到达时，服务从同一个 `zero3-web-rknn:2` 镜像启动临时容器。这样既能复用板上的 NPU 驱动，又能独立维护导出器和编译器的 Python 依赖。

## 一次请求经过哪些模块

```mermaid
flowchart TB
    UI["浏览器 · 六个功能页"] --> API["Flask API · 登录与路由"]
    API --> REG["Registry · 模型版本与文件"]
    API --> DEP["Deployments · 实例生命周期"]
    API --> JOB["Tasks · 后台任务调度"]
    API --> ENV["Environment · 转换就绪检查"]
    REG --> STORE["SQLite 与应用文件目录"]
    JOB --> STORE
    DEP --> STORE
    DEP --> TARGET["LocalTarget 或 RemoteTarget"]
    TARGET --> EDGE["推理会话 · ONNX Runtime CPU / RKNN Lite2 NPU"]
    JOB --> BATCH["DatasetJobs · 样本推理与报告"]
    BATCH --> DEP
    JOB --> CONV["ConversionJobs · 转换输入与产物"]
    CONV --> LAUNCH["Launcher / Container · 执行与资源限制"]
    LAUNCH --> IMG["一个 Docker 镜像 · 两套 Python 环境"]
    ENV -. 检查引擎与镜像 .-> IMG
```

| 改什么 | 从哪里开始 | 模块负责什么 |
| --- | --- | --- |
| 页面与表单 | [pages](../zero3/web/static/js/pages)、[components](../zero3/web/static/js/components) | 页面组织六个功能区。共享组件处理上传、张量编辑、图表和任务状态，通过 HTTP 调用服务。 |
| 服务入口 | [api.py](../zero3/web/api.py)、[config.py](../zero3/web/config.py) | 组装服务，校验身份和请求，映射 HTTP 状态码，返回 JSON 或文件。 |
| 模型与持久化 | [registry.py](../zero3/web/registry.py)、[uploads.py](../zero3/web/uploads.py)、[storage.py](../zero3/web/storage.py) | Registry 维护模型版本与后端文件的关系。上传模块校验媒体，Store 管理 SQLite 连接、任务查询、日志和对象目录。 |
| 实例与运行时 | [deployments.py](../zero3/web/deployments.py)、[target.py](../zero3/web/target.py)、[edge_runtime](../zero3/web/edge_runtime) | Deployments 决定何时允许启停或删除。Target 统一调用本机或远程代理。运行时拥有实际会话，负责张量匹配和推理。 |
| 异步任务与批测 | [tasks.py](../zero3/web/tasks.py)、[dataset_uploads.py](../zero3/web/dataset_uploads.py)、[dataset_jobs.py](../zero3/web/dataset_jobs.py) | 调度器记录任务状态与清理动作。上传模块限制文件数量和字节数。批测模块逐个推理、记录错误和生成报告。 |
| 模型转换 | [jobs.py](../zero3/web/conversion/jobs.py)、[environment.py](../zero3/web/conversion/environment.py)、[launcher.py](../zero3/web/conversion/launcher.py)、[container.py](../zero3/web/conversion/container.py)、[worker.py](../zero3/web/conversion/worker.py) | 按顺序负责输入与下载、就绪探测、准备工作目录并发布产物、运行限额容器、执行模型导出或编译。 |
| 板端安装 | [install.sh](../zero3/web/install.sh)、[install-converter.sh](../zero3/web/board/install-converter.sh)、[verify.py](../zero3/web/board/verify.py) | 准备服务账号和 Python 环境，安装或复用镜像，运行自检，切换应用版本并检查服务。 |

## 推理与转换怎样配合

一个模型版本最多关联一份 CPU 用 ONNX 和一份 NPU 用 RKNN。每份文件有各自的输入、输出张量声明。同版本 ONNX 可以为 RKNN 提供初始声明，最终以编译后的实际形状、顺序、数据类型和输入布局为准。

```mermaid
sequenceDiagram
    actor U as 使用者
    participant W as 管理服务
    participant C as 转换容器
    participant R as 模型仓库
    participant N as 板端推理会话
    U->>W: model.py、权重、构造参数
    W->>C: PyTorch 导出 ONNX
    C-->>W: 通过示例数值校验的 ONNX
    W-->>U: 第一步下载
    U->>W: 选择已有 ONNX 或第一步产物
    W->>C: 以 RK3566 为目标进行编译
    C-->>W: 非量化 RKNN 文件
    W-->>U: 第二步下载
    U->>R: 导入模型文件并确认张量
    U->>W: 启动实例并上传样本
    W->>N: 加载选择的后端并推理
    N-->>W: 原始输入、输出和耗时
    W-->>U: 调试视图或批测报告
```

第一步使用独立环境中的 PyTorch、ONNX 和 ONNX Runtime。第二步使用 RKNN-Toolkit2。两步各有任务 ID 和下载地址，可以直接从已有 ONNX 开始第二步。编译在 CPU 上执行。真板执行 RKNN 时才需要 RK3566 的 NPU、驱动和 Lite2。分机部署可通过 [板端代理](../zero3/web/agent.py) 与 [SSH 转发配置](../README.md#运行维护) 复用相同的推理接口。

## 数据放在哪里，失败时如何恢复

| 默认位置 | 内容与生命周期 |
| --- | --- |
| `/etc/zero3-model-console.env` | 首次安装生成的密码、状态目录、数据集目录。重装沿用已有配置。 |
| `/opt/zero3-model-console/current` | 指向按源码内容生成的应用版本。安装器先做自检，切换后检查 HTTP。如果新版本启动失败且存在上一版本，会恢复指针并重启。 |
| `/var/lib/zero3-model-console/state/` | `state.sqlite3` 保存版本、部署、任务与日志，`objects/` 保存托管的模型和媒体，`jobs/` 保存转换文件、输出及批测报告。 |
| `/var/lib/zero3-model-console/datasets/` | 供路径批测 API 使用。浏览器选中的样本另行临时上传，任务结束后清理。 |

- **模型与部署。** 每个版本最多一个部署实例，目标设备提供实时运行状态。批测占用实例时，停止、删除或更改部署会返回冲突。仓库删除前检查实例引用。
- **任务与产物。** 单个管理进程使用两个后台线程，同一时刻执行一个转换容器。容器禁用网络，以非 root 用户运行，只读挂载输入，只允许写入预建的单个输出文件。转换成功后才原子替换正式产物，批测结束后才发布完整的 JSONL。
- **重启与备份。** 服务启动时将中断的任务标记为失败，并写入日志。用户可重新提交，在部署总览重新启动本机会话。如需迁移，应在服务停止时一起复制配置和完整状态目录。会话、任务调度和批测占用都由单进程管理，部署多个管理进程需要另外协调这些状态。

## 怎样验收

| 验证层 | 观测结果 |
| --- | --- |
| 代码和服务 | Ruff 检查代码风格。集成测试覆盖真实 CPU 推理、张量声明、本地文件批测、部分失败报告、实例占用、删除保护、错误日志和远程代理。 |
| Linux 原生 x86_64 / ARM64 | 默认安装后，经 HTTP 提交两步转换，下载并比对 ONNX 的 16 个输出，检查 RKNN 编译产物。再次安装检查镜像复用、密码和已完成任务。 |
| 指定的 Radxa Bookworm KDE B1 | 校验发布镜像的 SHA-512，在带可写层的 B1 用户空间运行安装和转换，Docker 引擎、内核由 ARM64 验收主机提供。 |
| ZERO 3W 实体 NPU | 在目标板加载相同 RKNN，运行样本并比对 16 个输出，检验该板的驱动、设备权限与运行库。业务模型需要再用自己的样本验收。 |

[v0.3.0 验收结果](https://github.com/OmarXFlex/zero3-model-console/actions/runs/46881547548) · [自动验收工作流](../.github/workflows/verify.yml) · [真板 NPU 数值自检命令](../README.md#启用-rk3566-npu) · [图文使用指南](user-guide.md)
