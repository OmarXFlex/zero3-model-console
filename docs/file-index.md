# 项目文件索引

展开模块，点击文件名即可打开对应文件。[返回部署原理](how-it-works.md)

<details>
<summary>模型导入、推理与批测</summary>

**管理服务**　`zero3/web/`

| 文件 | 职责 |
| --- | --- |
| [`__init__.py`](../zero3/web/__init__.py) | 声明管理台 Python 包 |
| [`__main__.py`](../zero3/web/__main__.py) | 启动 Web 服务或板端代理，锁定数据目录 |
| [`api.py`](../zero3/web/api.py) | 认证、上传、部署、推理及下载的 HTTP 入口 |
| [`config.py`](../zero3/web/config.py) | 解析服务目录、设备地址和认证参数 |
| [`registry.py`](../zero3/web/registry.py) | 按版本登记模型文件、图标和结构图 |
| [`storage.py`](../zero3/web/storage.py) | 读写 SQLite，保存上传文件、任务和日志 |
| [`uploads.py`](../zero3/web/uploads.py) | 校验上传表单、图标及 SVG 结构图 |
| [`deployments.py`](../zero3/web/deployments.py) | 启停实例，防止批测期间停止或删除实例 |
| [`target.py`](../zero3/web/target.py) | 把推理请求交给本地会话或远程代理 |
| [`agent.py`](../zero3/web/agent.py) | 在远程板上接收模型和样本并执行推理 |
| [`tasks.py`](../zero3/web/tasks.py) | 调度后台任务，处理重启时中断的作业 |
| [`job_api.py`](../zero3/web/job_api.py) | 预约、任务提交、文件下载与保留的 HTTP 接口 |
| [`job_capacity.py`](../zero3/web/job_capacity.py) | 为任务原子预留名额与磁盘空间 |
| [`job_scheduler.py`](../zero3/web/job_scheduler.py) | 将可运行的转换与批测分配给两个工作线程 |
| [`job_artifacts.py`](../zero3/web/job_artifacts.py) | 管理文件保留期、读取保护和到期清理 |
| [`dataset_uploads.py`](../zero3/web/dataset_uploads.py) | 校验并暂存浏览器上传的批测文件 |
| [`dataset_jobs.py`](../zero3/web/dataset_jobs.py) | 逐文件推理，统计结果并生成 JSONL |

**推理运行时**　`zero3/web/edge_runtime/`

| 文件 | 职责 |
| --- | --- |
| [`__init__.py`](../zero3/web/edge_runtime/__init__.py) | 导出推理运行时的公共接口 |
| [`samples.py`](../zero3/web/edge_runtime/samples.py) | 读取 NPY、命名 NPZ 和目录样本 |
| [`tensors.py`](../zero3/web/edge_runtime/tensors.py) | 校验张量类型与形状，生成原始值预览 |
| [`sessions.py`](../zero3/web/edge_runtime/sessions.py) | 检查 ONNX，创建 CPU 或 NPU 推理会话 |

</details>

<details>
<summary>模型转换</summary>

**转换服务**　`zero3/web/conversion/`

| 文件 | 职责 |
| --- | --- |
| [`__init__.py`](../zero3/web/conversion/__init__.py) | 声明模型转换包 |
| [`environment.py`](../zero3/web/conversion/environment.py) | 检测 Docker 和转换镜像是否就绪 |
| [`jobs.py`](../zero3/web/conversion/jobs.py) | 准备转换输入，关联任务与可下载产物 |
| [`launcher.py`](../zero3/web/conversion/launcher.py) | 调度转换容器，校验并保存产物 |
| [`container.py`](../zero3/web/conversion/container.py) | 管理容器挂载、资源上限、超时和日志 |
| [`worker.py`](../zero3/web/conversion/worker.py) | 导出并校验 ONNX，或调用 Toolkit2 编译 RKNN |
| [`Dockerfile.rknn`](../zero3/web/conversion/Dockerfile.rknn) | 构建含两套 Python 环境的转换镜像 |
| [`check_image.py`](../zero3/web/conversion/check_image.py) | 在镜像内实测两步转换及示例数值 |
| [`model_template.py`](../zero3/web/conversion/model_template.py) | 定义模型构造、示例输入和输出名称 |

</details>

<details>
<summary>网页与交互</summary>

**页面**　`zero3/web/static/`

| 文件 | 职责 |
| --- | --- |
| [`index.html`](../zero3/web/static/index.html) | 加载页面样式和 JavaScript |
| [`styles.css`](../zero3/web/static/styles.css) | 共用按钮、卡片和弹窗的样式 |
| [`workspace.css`](../zero3/web/static/workspace.css) | 调试与转换页面的响应式布局 |
| [`js/app.js`](../zero3/web/static/js/app.js) | 页面路由、请求生命周期和设备状态 |
| [`js/api.js`](../zero3/web/static/js/api.js) | 封装 HTTP 请求、错误和任务等待 |
| [`js/job-upload.js`](../zero3/web/static/js/job-upload.js) | 一键预约、续期并提交已选文件 |
| [`js/ui.js`](../zero3/web/static/js/ui.js) | 共用图标、按钮、后端选择和弹窗 |
| [`js/pages/models.js`](../zero3/web/static/js/pages/models.js) | 模型卡片、导入、部署和删除 |
| [`js/pages/deployments.js`](../zero3/web/static/js/pages/deployments.js) | 实例状态、启动、停止和删除 |
| [`js/pages/debug.js`](../zero3/web/static/js/pages/debug.js) | 结构图、单样本调试与批测入口 |
| [`js/pages/conversion.js`](../zero3/web/static/js/pages/conversion.js) | 组合两步转换表单与历史记录 |
| [`js/pages/logs.js`](../zero3/web/static/js/pages/logs.js) | 按模型、阶段、级别和关键词查日志 |
| [`js/pages/device.js`](../zero3/web/static/js/pages/device.js) | 显示设备状态及可用推理后端 |

**共用组件**　`zero3/web/static/js/components/`

| 文件 | 职责 |
| --- | --- |
| [`import-model.js`](../zero3/web/static/js/components/import-model.js) | 收集模型、版本、图标和结构图 |
| [`deploy.js`](../zero3/web/static/js/components/deploy.js) | 选择部署后端并启动模型 |
| [`dataset-test.js`](../zero3/web/static/js/components/dataset-test.js) | 选择本地样本，运行批测并下载报告 |
| [`job-retention.js`](../zero3/web/static/js/components/job-retention.js) | 显示文件到期时间，切换长期保留 |
| [`rknn-tensors.js`](../zero3/web/static/js/components/rknn-tensors.js) | 从同版本或源 ONNX 读取 RKNN 张量规格 |
| [`tensor-list.js`](../zero3/web/static/js/components/tensor-list.js) | 逐项编辑输入、输出张量及顺序 |
| [`tensor-shape.js`](../zero3/web/static/js/components/tensor-shape.js) | 编辑固定维、动态维、标量和未知秩 |
| [`tensor-spec.js`](../zero3/web/static/js/components/tensor-spec.js) | 校验张量名称、类型、形状与输入布局 |
| [`tensor-slice.js`](../zero3/web/static/js/components/tensor-slice.js) | 按轴和坐标切出一维数据 |
| [`tensors.js`](../zero3/web/static/js/components/tensors.js) | 绘制原始张量并列出数值 |
| [`form-json.js`](../zero3/web/static/js/components/form-json.js) | 在表单与 JSON 之间同步配置 |
| [`config-editors.css`](../zero3/web/static/js/components/config-editors.css) | 参数与张量编辑器的样式 |

**转换表单**　`zero3/web/static/js/components/conversion/`

| 文件 | 职责 |
| --- | --- |
| [`onnx.js`](../zero3/web/static/js/components/conversion/onnx.js) | 粘贴模型代码、上传权重并导出 ONNX |
| [`parameters.js`](../zero3/web/static/js/components/conversion/parameters.js) | 编辑模型构造参数 |
| [`rknn.js`](../zero3/web/static/js/components/conversion/rknn.js) | 选择用于编译 RKNN 的 ONNX 来源 |
| [`availability.js`](../zero3/web/static/js/components/conversion/availability.js) | 依环境状态启用转换表单 |
| [`history.js`](../zero3/web/static/js/components/conversion/history.js) | 展示任务、错误、下载及第二步入口 |

</details>

<details>
<summary>板端安装与自检</summary>

**板端安装**　`zero3/web/`

| 文件 | 职责 |
| --- | --- |
| [`install.sh`](../zero3/web/install.sh) | 安装与升级服务，调用自检 |
| [`requirements.txt`](../zero3/web/requirements.txt) | 管理服务与 CPU 推理的 Python 依赖 |
| [`board/constraints.txt`](../zero3/web/board/constraints.txt) | 限定板端 Python 依赖版本 |
| [`board/install-converter.sh`](../zero3/web/board/install-converter.sh) | 构建或复用对应平台的转换镜像 |
| [`board/zero3-model-console.service`](../zero3/web/board/zero3-model-console.service) | 配置 systemd 服务账号、启动和重启 |
| [`board/verify.py`](../zero3/web/board/verify.py) | 验证 CPU、转换环境、HTTP 和真板 NPU |
| [`board/update-and-check-npu.sh`](../zero3/web/board/update-and-check-npu.sh) | 更新部署台，下载示例并运行板上 NPU 自检 |

</details>

<details>
<summary>测试与发布</summary>

**验收与回归**　`zero3/web/tests/`

| 文件 | 职责 |
| --- | --- |
| [`test_workflows.py`](../zero3/web/tests/test_workflows.py) | 测试模型注册、CPU 推理、任务和代理 |
| [`test_job_lifecycle.py`](../zero3/web/tests/test_job_lifecycle.py) | 测试并发预约、磁盘预算、调度、保留与恢复 |
| [`test_dataset_uploads.py`](../zero3/web/tests/test_dataset_uploads.py) | 测试批测上传、限制、报告和清理 |
| [`test_conversion_readiness.py`](../zero3/web/tests/test_conversion_readiness.py) | 测试镜像就绪状态及板端自检 |
| [`verify_containers.py`](../zero3/web/tests/verify_containers.py) | 从已安装的服务转换并下载两个产物 |
| [`verify_radxa_b1.sh`](../zero3/web/tests/verify_radxa_b1.sh) | 在 B1 镜像的 ARM64 用户空间验收并采集资源用量 |
| [`browser/test_console.py`](../zero3/web/tests/browser/test_console.py) | 在 Chromium 验证模型导入、部署启停、转换状态和批测报告 |
| [`browser/fixtures.py`](../zero3/web/tests/browser/fixtures.py) | 启动隔离的管理服务，控制转换任务状态 |
| [`browser/requirements.txt`](../zero3/web/tests/browser/requirements.txt) | 固定浏览器测试所用的 Playwright 版本 |

**配置与发布**　仓库根目录

| 文件 | 职责 |
| --- | --- |
| [`README.md`](../README.md) | 安装命令和阅读入口 |
| [`.gitattributes`](../.gitattributes) | 文本换行与二进制文件规则 |
| [`.gitignore`](../.gitignore) | 排除本机环境、运行数据和权重 |
| [`ruff.toml`](../ruff.toml) | Python 静态检查规则 |
| [`.github/workflows/verify.yml`](../.github/workflows/verify.yml) | 在 x86_64、ARM64 和 B1 用户空间验收安装与转换 |
| [`.github/workflows/browser-regression.yml`](../.github/workflows/browser-regression.yml) | 在主分支推送和拉取请求时运行网页端回归 |
| [`.github/workflows/release.yml`](../.github/workflows/release.yml) | 从已验收的提交发布安装脚本、自检脚本、手册和示例 |

</details>

<details>
<summary>文档、示例与插图</summary>

**配套资料**　仓库根目录

| 文件 | 职责 |
| --- | --- |
| [`docs/how-it-works.md`](how-it-works.md) | 单页部署原理与推理数据流 |
| [`docs/file-index.md`](file-index.md) | 按模块查找每个文件的职责 |
| [`docs/user-guide.md`](user-guide.md) | 用一个样本走通部署与推理 |
| [`docs/architecture.md`](architecture.md) | 查看服务分工、代码入口和数据位置 |
| [`docs/releases/v0.3.0.md`](releases/v0.3.0.md) | v0.3.0 功能、安装与验证说明 |
| [`docs/releases/v0.4.0.md`](releases/v0.4.0.md) | v0.4.0 新增功能、问题修复与升级命令 |
| [`docs/examples/conv-demo-rk3566.zip`](examples/conv-demo-rk3566.zip) | 合成示例的代码、权重、模型和输入 |
| [`docs/images/zero3w-console-banner.png`](images/zero3w-console-banner.png) | README 封面的部署流程示意图 |
| [`docs/images/model-backends.svg`](images/model-backends.svg) | 模型转换与 CPU、NPU 加载路径 |
| [`docs/images/onnx-conv-graph.svg`](images/onnx-conv-graph.svg) | 示例 ONNX 的输入、卷积节点、权重与输出 |
| [`docs/images/inference-data-flow.svg`](images/inference-data-flow.svg) | 模型和样本进入实例后的数据流向 |
| [`docs/images/import-tensors.png`](images/import-tensors.png) | RKNN 输入、输出张量的导入界面 |
| [`docs/images/debug-values.png`](images/debug-values.png) | 调试页的原始输入与输出 |
| [`docs/images/dataset-test.png`](images/dataset-test.png) | 本地文件批测及逐样本结果 |
| [`docs/images/zero3w-board-interfaces.png`](images/zero3w-board-interfaces.png) | ZERO 3W 正反面及接口位置 |
| [`docs/images/rk3566-soc-block-diagram.png`](images/rk3566-soc-block-diagram.png) | RK3566 芯片架构 |
| [`docs/images/zero3w-board-block-diagram.png`](images/zero3w-board-block-diagram.png) | ZERO 3W 板级硬件参考框图 |
| [`output/pdf/zero3w-how-it-works.pdf`](../output/pdf/zero3w-how-it-works.pdf) | 单页部署原理 PDF |
| [`output/pdf/zero3w-user-guide.pdf`](../output/pdf/zero3w-user-guide.pdf) | 单页使用手册 PDF |
| [`output/pdf/zero3w-architecture.pdf`](../output/pdf/zero3w-architecture.pdf) | 单页系统架构 PDF |
| [`output/pdf/zero3w-hardware-reference.pdf`](../output/pdf/zero3w-hardware-reference.pdf) | ZERO 3W 板卡接口、RK3566 芯片架构和板级框图 |

</details>
