# 模型部署台是怎样工作的

**一句话概括**　这套系统让你在一个网页里按版本管理模型，在 ZERO 3W 上选择 CPU 或 NPU 运行，并用自己的样本查看原始输出。

[操作手册](user-guide.md) · [下载本文 PDF](../output/pdf/zero3w-how-it-works.pdf) · [逐文件索引](#项目文件索引)

## 为什么要做

在板上来回切换模型，原本要记住每版权重的位置、该用哪种运行库、启动哪段脚本，以及输入要整理成什么形状。系统把文件、推理后端和张量规格登记在同一模型版本下。换模型时，选择目标版本、启动实例、上传样本，就能在同一位置对照输出和错误日志。

## 为什么不同模型能共用部署流程

![PyTorch 代码和权重可导出 ONNX。ONNX 由 CPU 运行，或编译成 RK3566 的 RKNN 后由板载 NPU 运行。](images/model-backends.svg)

- **CPU 路径**　在导入单文件 ONNX 时，系统校验计算图，读出输入和输出的名称、数据类型与形状。启动时 ONNX Runtime 按图执行，管理台可以复用同一段推理代码。其他框架训练的模型也可先自行导出兼容的 ONNX，再从这个入口接入。[模型检查与会话](../zero3/web/edge_runtime/sessions.py) · [ONNX IR 规范](https://onnx.ai/onnx/repo-docs/IR.html)
- **NPU 路径**　可直接导入为 RK3566 编译的 RKNN，也可用 RKNN-Toolkit2 从 ONNX 编译。板上由 RKNN-Toolkit-Lite2 加载模型并调用 NPU 驱动。导入时可从源 ONNX 读取张量规格或手填，输入顺序、类型、形状与布局要按编译结果确认。能否编译取决于算子和形状，板上执行还需要匹配的运行库和驱动。[转换实现](../zero3/web/conversion/worker.py) · [Rockchip 工具链](https://github.com/airockchip/rknn-toolkit2) · [Radxa 板端配置](https://docs.radxa.com/en/zero/zero3/app-development/ai/rknn-install)
- **从原始权重开始**　PyTorch 的 `state_dict` 需要搭配定义网络的 `model.py`。转换器调用 `build_model(config)` 重建网络，严格加载权重，用 `example_inputs(config)` 和 `OUTPUT_NAMES` 导出 ONNX，再用同一样本与 PyTorch 输出比对。第二步面向 RK3566，当前使用非量化编译。两个产物可分别下载。[可下载的代码模板](../zero3/web/conversion/model_template.py)

默认安装在已启动的 B1 系统上构建或复用 Docker 镜像 `zero3-web-rknn:2`。它为两步转换提供独立的 Python 环境。部署实例推理时使用板上的运行库。[安装逻辑](../zero3/web/board/install-converter.sh)

## 一个 ONNX 文件里有什么

下面的字段和值直接取自配套示例 `check.onnx`。最外层 `ModelProto` 声明文件结构版本 `ir_version = 8`，其 `opset_import` 中标准算子域的版本为 17。内部 `GraphProto` 以张量名连接输入、计算节点和输出。[下载卷积示例](https://github.com/OmarXFlex/zero3-model-console/releases/download/v0.3.0/conv-demo-rk3566.zip) · [ONNX 图与节点定义](https://onnx.ai/onnx/repo-docs/IR.html)

![示例的 main_graph 中，输入 x 和两个 initializer 流入一个 Conv 节点，生成输出 y。](images/onnx-conv-graph.svg)

| 图中的字段 | 示例文件中的内容 |
| --- | --- |
| `graph.input`、`graph.output` | 输入 `x` 和输出 `y` 都是 `float32 [1, 1, 4, 4]`，表示一个样本、一个通道、四行四列。 |
| `graph.initializer` | `network.weight` 的形状为 `[1, 1, 1, 1]`，值为 `0.5`。`network.bias` 的形状为 `[1]`，值为 `-1`。参数随文件保存。 |
| `graph.node` | 唯一节点 `/network/Conv` 按顺序读取 `x`、权重、偏置，执行 1×1 卷积并写出 `y`。 |

**可复核的结果**　把 `sample.npz` 中的 0 到 15 输入该模型，`y = 0.5 × x − 1`，首值为 `-1`，末值为 `6.5`。用同一套部署与推理接口加载仓库测试中的逐元素取负模型，输入形状改为 `[N, 2]`，传入 `[[-2, -1]]` 会得到 `[[2, 1]]`。真板上可把同一份 `sample.npz` 交给 `check.rknn`，核对这 16 个输出。[取负模型示例](../zero3/web/tests/test_workflows.py) · [真板自检命令](https://github.com/OmarXFlex/zero3-model-console/blob/v0.3.0/README.md#启用-rk3566-npu)

<details>
<summary>查看卷积示例的完整 4×4 输出</summary>

```text
-1.0  -0.5   0.0   0.5
 1.0   1.5   2.0   2.5
 3.0   3.5   4.0   4.5
 5.0   5.5   6.0   6.5
```

</details>

## 一次运行的数据怎样流动

![导入的模型版本提供文件和张量规格，启动后建立会话。浏览器提交的样本经过校验进入会话，网页收到原始预览，批测任务生成 JSONL 报告。](images/inference-data-flow.svg)

| 环节 | 输入 | 产生什么 |
| --- | --- | --- |
| 可选转换 | `model.py` + `.pt/.pth` 权重，或已有 ONNX | 第一步导出 ONNX。第二步接受上传的 ONNX、仓库文件或成功的第一步任务，产生 RKNN。要部署产物时，将其导入模型仓库。 |
| 导入与启动 | 名称、版本、ONNX 或 RKNN、对应张量规格 | 文件存入 `objects/`，版本与规格登记到 SQLite。可附 SVG 结构图供调试时对照。创建部署记录后，点击启动才加载推理会话。同一版本切换后端时先停止实例。 |
| 单样本推理 | 一个输入可用 `.npy`，多个输入用按张量名称保存的 `.npz` | `POST /api/deployments/<id>/infer` 返回 `inputs`、`outputs` 和 `elapsed_ms`。每个张量给出名称、类型和实际形状，按 C 顺序最多预览前 512 个原始值。 |
| 本地数据集批测 | 在浏览器选择样本文件或文件夹 | 后台逐文件复用运行中的会话，返回成功数、失败数和首个成功预览。`samples.jsonl` 每行记录文件名、序号及耗时或错误。 |

同一模型版本可分别保存 CPU 和 NPU 文件，最多对应一个部署实例。不同版本可按板上资源同时运行。样本的归一化、轴顺序等必须符合训练约定，类别标签等业务含义由使用者解释。部署记录、任务和日志存入 `state.sqlite3`，转换产物和批测报告位于 `jobs/`。[数据目录](architecture.md#数据存在哪里) · [推理接口](../zero3/web/api.py)

## 项目文件索引

按目录展开可查看每个文件的职责。排查模型切换先看部署与运行时，排查转换先看转换任务、容器和工作进程。

<details>
<summary>仓库与发布</summary>

| 文件 | 职责 |
| --- | --- |
| [README.md](../README.md) | 板端安装、登录和各文档的入口。 |
| [.gitattributes](../.gitattributes) | 约定文本换行，并将 PDF 按二进制文件处理。 |
| [.gitignore](../.gitignore) | 排除本机环境、运行数据和散落的模型权重。 |
| [ruff.toml](../ruff.toml) | 配置 Python 静态检查规则。 |
| [.github/workflows/verify.yml](../.github/workflows/verify.yml) | 在 x86_64、ARM64 和 Radxa B1 用户空间验收安装、转换与重装。 |
| [.github/workflows/release.yml](../.github/workflows/release.yml) | 把通过验收的 v0.3.0 提交、安装脚本、手册和示例发布到 GitHub Release。 |

</details>

<details>
<summary>管理服务与存储 · zero3/web/</summary>

| 文件 | 职责 |
| --- | --- |
| [__init__.py](../zero3/web/__init__.py) | 声明管理台 Python 包。 |
| [__main__.py](../zero3/web/__main__.py) | 解析启动参数，用 Waitress 运行管理台或板端代理，并锁定数据目录。 |
| [api.py](../zero3/web/api.py) | 组装 Flask 服务，处理认证、上传、启停、推理、任务和下载请求。 |
| [config.py](../zero3/web/config.py) | 读取服务目录、远程设备地址与认证配置，统一参数和错误处理。 |
| [registry.py](../zero3/web/registry.py) | 将模型名称、版本和后端文件关联起来，管理图标、结构图及删除条件。 |
| [storage.py](../zero3/web/storage.py) | 管理 SQLite、上传文件、任务状态与日志查询。 |
| [uploads.py](../zero3/web/uploads.py) | 读取上传字段，校验图标和 SVG 结构图。 |
| [deployments.py](../zero3/web/deployments.py) | 创建和启停实例，汇总目标状态，保护正在批测的实例。 |
| [target.py](../zero3/web/target.py) | 统一调用本地会话或远程代理，返回张量预览与推理耗时。 |
| [agent.py](../zero3/web/agent.py) | 在远程推理板接收模型与样本，执行启停和推理。 |
| [tasks.py](../zero3/web/tasks.py) | 后台调度转换与批测，记录进度，处理重启中断的任务。 |
| [dataset_uploads.py](../zero3/web/dataset_uploads.py) | 校验浏览器上传的文件、相对名称、数量和大小，暂存批测样本。 |
| [dataset_jobs.py](../zero3/web/dataset_jobs.py) | 逐样本调用已部署的模型，统计成功或失败并写出 JSONL。 |

</details>

<details>
<summary>板端安装与自检 · zero3/web/</summary>

| 文件 | 职责 |
| --- | --- |
| [install.sh](../zero3/web/install.sh) | 安装服务、依赖及可选转换镜像，执行自检并切换到新版本。 |
| [requirements.txt](../zero3/web/requirements.txt) | 列出管理服务、ONNX 检查及 CPU 推理所需的 Python 依赖。 |
| [board/constraints.txt](../zero3/web/board/constraints.txt) | 为板端支持的 Python 版本约束依赖版本。 |
| [board/install-converter.sh](../zero3/web/board/install-converter.sh) | 准备 Docker，按平台和构建文件指纹复用或构建转换镜像。 |
| [board/zero3-model-console.service](../zero3/web/board/zero3-model-console.service) | 定义管理台的 systemd 账号、监听地址、启动与重启行为。 |
| [board/verify.py](../zero3/web/board/verify.py) | 检查 CPU 推理、容器和 HTTP 服务，也可在真板对照样例验证 NPU 数值。 |

</details>

<details>
<summary>推理运行时 · zero3/web/edge_runtime/</summary>

| 文件 | 职责 |
| --- | --- |
| [__init__.py](../zero3/web/edge_runtime/__init__.py) | 导出样本读取、张量校验、模型检查和会话接口。 |
| [samples.py](../zero3/web/edge_runtime/samples.py) | 读取 NPY 和命名 NPZ，亦支持在配置的数据集根目录中遍历样本。 |
| [tensors.py](../zero3/web/edge_runtime/tensors.py) | 校验张量名、类型、形状和动态维，生成有长度上限的原始值预览。 |
| [sessions.py](../zero3/web/edge_runtime/sessions.py) | 检查 ONNX 图与可用硬件，分别创建 ONNX Runtime 和 RKNN Lite2 会话。 |

</details>

<details>
<summary>模型转换 · zero3/web/conversion/</summary>

| 文件 | 职责 |
| --- | --- |
| [__init__.py](../zero3/web/conversion/__init__.py) | 声明模型转换包。 |
| [environment.py](../zero3/web/conversion/environment.py) | 检测本机 Docker 和转换镜像是否就绪，供网页查询。 |
| [jobs.py](../zero3/web/conversion/jobs.py) | 准备代码、权重或源 ONNX，关联前一步任务并定位可下载的产物。 |
| [launcher.py](../zero3/web/conversion/launcher.py) | 暂存转换输入，串行调用转换器，检查并发布生成的文件。 |
| [container.py](../zero3/web/conversion/container.py) | 以受限资源运行短时转换容器，控制挂载、超时和日志长度。 |
| [worker.py](../zero3/web/conversion/worker.py) | 加载 PyTorch 权重、导出并核对 ONNX，或调用 Toolkit2 编译 RKNN。 |
| [Dockerfile.rknn](../zero3/web/conversion/Dockerfile.rknn) | 构建同一个 Docker 镜像，将 ONNX 导出与 RKNN 编译依赖分别安装。 |
| [check_image.py](../zero3/web/conversion/check_image.py) | 在镜像内执行两步转换，用参考卷积比对 ONNX 数值并检查 RKNN 产物。 |
| [model_template.py](../zero3/web/conversion/model_template.py) | 网页提供的 model.py 模板，定义网络构造、样例输入和输出名称。 |

</details>

<details>
<summary>网页入口与页面 · zero3/web/static/</summary>

| 文件 | 职责 |
| --- | --- |
| [index.html](../zero3/web/static/index.html) | 加载样式与 JavaScript，提供侧栏和页面内容容器。 |
| [styles.css](../zero3/web/static/styles.css) | 定义全局排版、主题、按钮、卡片和对话框样式。 |
| [workspace.css](../zero3/web/static/workspace.css) | 安排调试、两步转换等工作区的布局与响应式显示。 |
| [js/app.js](../zero3/web/static/js/app.js) | 按 URL 切换六个页面，管理请求生命周期和设备状态。 |
| [js/api.js](../zero3/web/static/js/api.js) | 封装前端 HTTP 请求、错误响应、任务状态及可取消等待。 |
| [js/ui.js](../zero3/web/static/js/ui.js) | 提供共用按钮、图标、后端选择、模态框与操作反馈。 |
| [js/pages/models.js](../zero3/web/static/js/pages/models.js) | 展示模型版本卡片，连接导入、部署、调试和删除操作。 |
| [js/pages/deployments.js](../zero3/web/static/js/pages/deployments.js) | 刷新部署状态，处理启动、停止与删除实例。 |
| [js/pages/debug.js](../zero3/web/static/js/pages/debug.js) | 切换模型及结构图，运行单样本，组合张量结果与批测面板。 |
| [js/pages/conversion.js](../zero3/web/static/js/pages/conversion.js) | 将两步转换表单、环境状态和任务历史组合为一个页面。 |
| [js/pages/logs.js](../zero3/web/static/js/pages/logs.js) | 按模型、阶段、级别与关键词查询日志。 |
| [js/pages/device.js](../zero3/web/static/js/pages/device.js) | 显示目标设备的平台、在线状态和可用推理后端。 |

</details>

<details>
<summary>网页组件 · zero3/web/static/js/components/</summary>

| 文件 | 职责 |
| --- | --- |
| [import-model.js](../zero3/web/static/js/components/import-model.js) | 构建导入弹窗，收集模型文件、版本、图标和 SVG 结构图。 |
| [deploy.js](../zero3/web/static/js/components/deploy.js) | 构建部署与启动对话框，按模型文件和设备能力提供后端选择。 |
| [dataset-test.js](../zero3/web/static/js/components/dataset-test.js) | 选择本机样本或文件夹，提交批测、追踪任务并下载报告。 |
| [rknn-tensors.js](../zero3/web/static/js/components/rknn-tensors.js) | 从同版本或源 ONNX 读取 RKNN 张量规格，也可手动修订。 |
| [tensor-list.js](../zero3/web/static/js/components/tensor-list.js) | 逐项编辑和展示有序的输入、输出张量。 |
| [tensor-shape.js](../zero3/web/static/js/components/tensor-shape.js) | 编辑每条轴的长度，支持标量、动态维及未知秩。 |
| [tensor-spec.js](../zero3/web/static/js/components/tensor-spec.js) | 验证前端张量声明的名称、类型、形状和输入布局。 |
| [tensor-slice.js](../zero3/web/static/js/components/tensor-slice.js) | 在已返回的预览中选择轴和固定坐标，提取一维切片。 |
| [tensors.js](../zero3/web/static/js/components/tensors.js) | 显示张量原始数值列表和按索引绘制的图形。 |
| [form-json.js](../zero3/web/static/js/components/form-json.js) | 在表单编辑和 JSON 源文本之间同步并校验同一份配置。 |
| [config-editors.css](../zero3/web/static/js/components/config-editors.css) | 控制参数编辑器、张量卡片与形状输入控件的排版。 |

</details>

<details>
<summary>转换页面组件 · zero3/web/static/js/components/conversion/</summary>

| 文件 | 职责 |
| --- | --- |
| [onnx.js](../zero3/web/static/js/components/conversion/onnx.js) | 提供代码粘贴、模板下载、权重和可选样例输入的导出表单。 |
| [parameters.js](../zero3/web/static/js/components/conversion/parameters.js) | 编辑 build_model 使用的构造参数。 |
| [rknn.js](../zero3/web/static/js/components/conversion/rknn.js) | 选择上传文件、仓库模型或前一步任务作为 RKNN 编译的 ONNX 来源。 |
| [availability.js](../zero3/web/static/js/components/conversion/availability.js) | 查询转换环境，控制两步表单的可用状态。 |
| [history.js](../zero3/web/static/js/components/conversion/history.js) | 展示任务状态、错误与下载，并将成功的 ONNX 交给第二步。 |

</details>

<details>
<summary>验收与回归测试 · zero3/web/tests/</summary>

| 文件 | 职责 |
| --- | --- |
| [test_workflows.py](../zero3/web/tests/test_workflows.py) | 覆盖模型注册、真实 CPU 推理、任务、实例保护和板端代理等流程。 |
| [test_dataset_uploads.py](../zero3/web/tests/test_dataset_uploads.py) | 覆盖浏览器批量上传、大小限制、报告、清理及远端推理。 |
| [test_conversion_readiness.py](../zero3/web/tests/test_conversion_readiness.py) | 覆盖镜像与 Docker 就绪状态、板端推理自检等分支。 |
| [verify_containers.py](../zero3/web/tests/verify_containers.py) | 通过已安装服务实际转换、下载两种产物，并核对示例数值。 |
| [verify_radxa_b1.sh](../zero3/web/tests/verify_radxa_b1.sh) | 校验指定 B1 磁盘镜像，在其 ARM64 用户空间运行安装、转换与测试。 |

</details>

<details>
<summary>文档、示例与插图</summary>

| 文件 | 职责 |
| --- | --- |
| [docs/how-it-works.md](how-it-works.md) | 本文的在线版，包含模型原理、数据流和逐文件索引。 |
| [docs/user-guide.md](user-guide.md) | 以一次可复现的推理介绍页面操作。 |
| [docs/architecture.md](architecture.md) | 一页概览服务分工、代码入口与数据位置。 |
| [docs/releases/v0.3.0.md](releases/v0.3.0.md) | v0.3.0 的发布说明、能力与安装入口。 |
| [docs/examples/conv-demo-rk3566.zip](examples/conv-demo-rk3566.zip) | 可下载的合成卷积示例，含模型代码、权重、ONNX、RKNN 与一份输入。 |
| [docs/images/model-backends.svg](images/model-backends.svg) | 图一，模型文件经过转换、运行库和硬件的路径。 |
| [docs/images/onnx-conv-graph.svg](images/onnx-conv-graph.svg) | 图二，从示例 ONNX 解读输入、参数、卷积节点和输出。 |
| [docs/images/inference-data-flow.svg](images/inference-data-flow.svg) | 图三，模型、样本以及单样本与批测结果的流向。 |
| [docs/images/import-tensors.png](images/import-tensors.png) | 演示导入 RKNN 时如何查看输入输出张量。 |
| [docs/images/debug-values.png](images/debug-values.png) | 展示示例模型的原始输入和输出。 |
| [docs/images/dataset-test.png](images/dataset-test.png) | 展示本地文件批测和逐样本结果。 |
| [output/pdf/zero3w-how-it-works.pdf](../output/pdf/zero3w-how-it-works.pdf) | 本文的可下载 PDF，含流程图与逐文件索引。 |
| [output/pdf/zero3w-user-guide.pdf](../output/pdf/zero3w-user-guide.pdf) | 使用手册的单页 PDF。 |
| [output/pdf/zero3w-architecture.pdf](../output/pdf/zero3w-architecture.pdf) | 系统架构手册的单页 PDF。 |

</details>
