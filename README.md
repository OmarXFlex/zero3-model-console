# ZERO 3W 模型部署台

在 Radxa ZERO 3W 上用浏览器管理多个模型版本，部署时选择 ONNX Runtime CPU 或 RK3566 NPU。模型仓库、部署总览、模型调试、模型转换、日志管理和设备管理各有独立页面。桌面布局把同一功能的操作集中到一屏，较长的表单、张量和日志可以在各自区域内滚动。小屏幕按阅读顺序纵向排列。

**[图文使用指南](docs/user-guide.md)** · **[系统架构手册](docs/architecture.md)**

离线 PDF 已嵌入中文字体、示例张量曲线和架构图。[下载使用指南 PDF](https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/main/output/pdf/zero3w-user-guide.pdf) · [下载架构手册 PDF](https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/main/output/pdf/zero3w-architecture.pdf)

## 新板一键安装

**v0.3.0** 在已经启动的操作系统上安装模型部署台和一个 RKNN 转换镜像。同一镜像提供 PyTorch → ONNX 和 ONNX → RKNN 两步转换。安装目标是已联网的 64 位 Radxa OS 或 Debian，包括 ZERO 3W Bookworm KDE B1。安装器使用 systemd、APT 和 Python 3.9–3.12。首次安装需要网络和足够存放 Docker 基础层、两套工具依赖及模型文件的磁盘空间。安装器按需补齐应用依赖，复用兼容的本地转换镜像。[安装与转换验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/workflows/verify.yml)

在新板的主目录执行下面一行。脚本和管理台源码都取自 v0.3.0 版本分支。

```bash
curl -fsSL --retry 3 https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/refs/heads/release/v0.3.0/zero3/web/install.sh -o install-zero3-console.sh && sudo env ZERO_CONSOLE_REF=refs/heads/release/v0.3.0 bash install-zero3-console.sh
```

安装器运行 ONNX CPU 数值自检，启动系统服务并检查登录后的设备接口。默认以服务账号在同一镜像中导出小型卷积的 ONNX，数值比对通过后继续编译并检查 RK3566 的 RKNN 文件。安装失败时，终端会显示出错的步骤。重复执行会重装同一版本，保留已有模型、日志、数据集和密码。需要跟随 `main` 更新时，将命令中的两处 `refs/heads/release/v0.3.0` 都改为 `refs/heads/main`。系统重启后，可以在部署总览重新启动实例。

在同一局域网打开安装器输出的 `http://板子IP:8765/`。用户名为 `admin`，密码由每台设备第一次安装时随机生成，在板子上用下面的命令查看。

```bash
sudo grep '^ZERO_WEB_PASSWORD=' /etc/zero3-model-console.env
```

板子只承担推理时可使用 `sudo bash install-zero3-console.sh --runtime-only`。此模式运行仓库、部署、调试、批测、日志管理和设备页，可直接导入在其他机器编译好的 RKNN。完整安装使用 Docker 在独立容器内运行粘贴的代码，服务账户因此需要本机 Docker 访问权。

### Radxa Bookworm KDE B1 验收

目标磁盘镜像是 `rsdk-b1/radxa-zero3_bookworm_kde_b1.output_512.img.xz`。发布方列出了压缩包的 SHA-512。该镜像包含 Debian 12.11、`linux-image-radxa-zero3 6.1.84-10` 和 `rknpu2-rk356x`、`python3-rknnlite2` 2.3.0-1。[Radxa 发布与校验值](https://github.com/radxa-build/radxa-zero3/releases/tag/rsdk-b1)

| 验收环境 | 实际检查 |
| --- | --- |
| 原版 B1 磁盘的可写副本，ARM64 虚拟机 | 启动镜像中的 systemd，安装服务、加载 Lite2、登录、启动 CPU 模型、比对原始输入输出、检查批测和持久化。虚拟机使用适配 VirtIO 的 Debian 内核。 |
| GitHub 原生 ARM64 与 x86_64 Linux | 执行完整一键命令，构建一个业务转换镜像。用微型卷积网络提交两个真实任务，校验下载的 ONNX 数值和 RKNN 文件头，并检查重装能否复用同一镜像、保留任务和凭据。 |
| GitHub ARM64 上的同一张 B1 磁盘 | 验证磁盘 SHA-512，只读挂载并用临时可写层启动 B1 用户空间。在 B1 用户空间执行默认完整安装。B1 服务连接同一 ARM64 宿主的 Docker，复用已构建的同一镜像，执行转换、下载和 API 回归。 |

ZERO 3W 真板上的 NPU 驱动、设备节点、内存容量和实际模型的算子支持，需要在对应硬件上验证。下面的步骤可复测 NPU 后端。[自动验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/workflows/verify.yml)

### 启用 RK3566 NPU

管理台使用 Radxa OS 已安装的 NPU 驱动。安装器优先复用板上的 Lite2 Python 运行库，检测到 RK3566 且缺少该库时才在应用虚拟环境补装。设备页列出当前实际可用的后端。若板卡仅显示 CPU，在板上打开 `sudo rsetup`，依次选择 **Overlays → Manage overlays → Enable NPU**，然后重启。运行 RKNN 还取决于板卡驱动、运行库版本以及模型对 RK3566 的算子支持。[Radxa 板端安装说明](https://docs.radxa.com/en/zero/zero3/app-development/ai/rknn-install)

在真板上可用与 CI 相同的卷积样本做数值验收。将示例 ZIP 中的 `check.rknn` 和 `sample.npz` 解压到服务账号可读的目录，例如 `/tmp/model-example-ARM64`，然后执行以下命令。它会通过 Lite2 加载模型，在 RK3566 上运行并比对全部 16 个输出。缺少设备节点、模型加载失败或结果超差都会返回非零状态。[下载本版验收样本](https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/refs/heads/release/v0.3.0/docs/examples/conv-demo-rk3566.zip) · [v0.3.0 自动验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/runs/46881547548)

```sh
cd /opt/zero3-model-console/current
sudo -u zero3-console ./venv/bin/python -m zero3.web.board.verify npu --fixtures /tmp/model-example-ARM64
```

## 第一次部署与调试

1. **模型仓库**。选择「导入模型」，填写名称和版本，可上传图标及 SVG 结构图。CPU 入口接收单文件 `.onnx`，NPU 入口接收为 RK3566 编译的 `.rknn`。同一名称和版本可各保存一份，图标按模型共享，架构图按版本保存。
2. **部署总览**。在仓库点「部署」并选择后端，然后在部署总览点「启动」。运行中、已停止、启动失败和设备失联都有对应状态。运行中切换后端时先停止会话。
3. **模型调试**。选择版本后同步显示其结构图。上传一个 `.npy` 文件，或上传以各输入张量名为键的 `.npz`。页面绘制模型实际收到和返回的原始张量，显示名称、数据类型、形状与数值。多维张量可以指定轴和其他轴的坐标。为限制板端传输量，每个张量默认返回存储顺序的前 512 个元素，切片超出范围时会显示提示。
4. **数据集测试**。在浏览器里从自己的电脑多选 `.npy`、`.npz` 样本，或选择包含样本的文件夹，再点「运行数据集测试」。每批默认最多 1,000 个文件，合计 256 MiB。结果列出成功数、失败数和首个成功样本的原始张量，可下载逐样本 JSONL 报告。成功数统计通过推理的文件，计算识别准确率还需要标签。原有自动化可继续通过 JSON `{"path": "..."}` 提交管理服务主机上的路径。
5. **删除和日志**。部署总览的「删除」可停止并移除实例。仓库的「删除」移除选定版本及平台托管的模型文件，有实例引用时会提示先移除实例。日志按模型、版本、阶段、级别和关键词查询，保留部署、推理、调试、转换和批测的错误。

### 导入 RKNN 时确认输入与输出

1. 选择 NPU，上传为 RK3566 编译的 `.rknn`。若仓库已有同版本 ONNX，弹窗会直接列出输入张量和输出张量。确认与编译结果一致即可导入。
2. 若 ONNX 保存在本机，选择编译时使用的**源 ONNX 模型**。管理台读取计算图的输入和输出，按原顺序显示名称、数据类型和形状。此操作只读取张量信息，仓库仍由「导入模型」按钮写入。编译或运行时的类型、布局或形状有变化时，点「调整张量」填写实际值。
3. 只有 RKNN 时，点「手动定义张量」。例如定义一个 `float32` 输入 `iq`，在「轴 0」填 `128`，点「添加轴」再填 `2`。输出 `modulation_logits` 的「轴 0」填 `11`。多输入、输出可按编译顺序增删和移动。标量可直接选择「标量 []」，已知秩的动态维可填 `?` 或符号维名。已有张量声明也可通过「高级 JSON」导入。

### 模型术语

| 名称 | 在管理台中的含义 |
| --- | --- |
| 输入张量、输出张量 | 一次推理传入和返回的多维数组。NPZ 按输入张量名称绑定，RKNN Runtime 按编译顺序接收输入和返回输出。 |
| 数据类型（dtype）、形状（shape）、秩（rank） | `float32 [128, 2]` 表示每个元素是 32 位浮点数，两个轴的长度分别为 128 和 2，秩为 2。`[]` 表示标量，`[1]` 是长度为 1 的向量。 |
| 输入布局（layout） | 说明数据各轴的含义。图像输入的 NCHW 为批次、通道、高、宽，NHWC 为批次、高、宽、通道。选择布局向运行时说明已有数组的存放方式。 |
| 模型构造参数、PyTorch 权重 | 构造参数如 `num_classes` 传给 `build_model(config)` 和 `example_inputs(config)`。权重文件中的 `state_dict` 保存模型的参数和持久缓冲区。 |
| ONNX 模型、RKNN 编译模型、推理后端 | PyTorch 导出 ONNX 计算图，RKNN-Toolkit2 将 ONNX 编译为目标芯片的 RKNN 文件。CPU 和 NPU 是计算设备，ONNX Runtime 和 RKNN Runtime 执行推理。 |
| 原始输出、logits | 调试图显示运行时返回的张量。示例分类器返回 11 个 logits，页面按原始数值绘图。 |

术语对应 ONNX 的图输入输出与张量形状、Rockchip 的输入输出张量属性，以及 PyTorch 的状态字典。[ONNX IR 规范](https://onnx.ai/onnx/repo-docs/IR.html) · [Rockchip 运行时接口](https://github.com/airockchip/rknn-toolkit2/blob/master/rknpu2/runtime/Linux/librknn_api/include/rknn_api.h) · [PyTorch 模型保存与加载](https://docs.pytorch.org/tutorials/beginner/saving_loading_models.html)

## 两步模型转换

两步表单与任务记录位于同一页。步骤标题下会分别显示对应转换环境是否就绪及原因，安装或修复 Docker 后可以点「检查转换环境」。

1. **PyTorch → ONNX**。页面提供可下载的 `model.py` 模板和填写规范。粘贴模型代码，上传与网络结构匹配的 `.pt` 或 `.pth` `state_dict`。`build_model(config)` 返回模型，`example_inputs(config)` 返回按 `forward` 参数顺序排列的命名张量，`OUTPUT_NAMES` 声明输出名。转换器严格加载参数，以推理模式导出 opset 17，并用 ONNX Runtime 核对示例输出。成功后可单独下载 ONNX。
2. **ONNX → RKNN**。选择第一步的成功任务、仓库里已有的 ONNX，或上传 ONNX 文件，调用 RKNN-Toolkit2 针对 RK3566 编译。默认使用非量化编译。成功后可单独下载 RKNN，随后在同版本的 NPU 入口导入。编译失败时，第一步的 ONNX 仍可以下载。转换记录会展示具体错误。[Rockchip 工具链](https://github.com/airockchip/rknn-toolkit2)

## 在电脑上运行

在克隆的项目根目录用 Python 3.10–3.12 安装依赖，运行下面的命令。默认只监听本机，数据保存在当前目录的 `.zero-web/`。Windows 可改用 `py -3.12 -m venv .venv`，通过 `.venv\Scripts\python.exe -m pip install -r zero3/web/requirements.txt` 安装，再双击 `model-web.cmd`。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r zero3/web/requirements.txt
.venv/bin/python -m zero3.web
```

打开 [本机部署台](http://127.0.0.1:8765/)。电脑也要执行两步转换时，须安装支持 Linux 容器的 Docker，在项目根目录构建一个转换镜像。

```sh
docker build -t zero3-web-rknn:2 -f zero3/web/conversion/Dockerfile.rknn zero3/web/conversion
```

## 运行维护

```sh
systemctl status zero3-model-console
sudo journalctl -u zero3-model-console -n 60
sudo systemctl restart zero3-model-console
```

`/etc/zero3-model-console.env` 中的 `ZERO_WEB_HOME` 控制服务存储位置，`ZERO_DATASET_ROOT` 控制路径批测 API 可读取的目录。网页直接上传浏览器所选的样本文件。登录密码存放在同一份仅 root 可读的文件中。局域网以外访问宜通过 SSH 隧道或 HTTPS 反向代理。

较大模型可以在内存更多的 Linux 工作站上编译，再把生成的 RKNN 导入板子。分离管理端与推理端时，在板端设置 `ZERO_AGENT_TOKEN` 后运行 `python -m zero3.web --agent --host 127.0.0.1 --port 8766`，在管理机执行 `ssh -N -L 18766:127.0.0.1:8766 用户名@板子地址`。管理机设置 `ZERO_AGENT_URL=http://127.0.0.1:18766` 和相同的 `ZERO_AGENT_TOKEN` 后启动服务，数据集路径始终由管理机解析。

## 工程结构与验证

| 路径 | 职责 |
| --- | --- |
| `zero3/web/static/js/pages`、`components` | 六个页面、上传表单、任务状态和张量绘图 |
| `api.py`、`config.py` | HTTP 路由、身份校验、配置 |
| `registry.py`、`uploads.py`、`storage.py` | 模型版本与后端文件、上传校验、SQLite 元数据与日志 |
| `deployments.py`、`target.py`、`agent.py` | 实例启停、本机与板端通信 |
| `edge_runtime/` | 命名张量、数据集读取、CPU / NPU 会话 |
| `tasks.py`、`dataset_uploads.py`、`dataset_jobs.py` | 作业调度、样本暂存、逐样本推理与报告 |
| `conversion/jobs.py`、`environment.py`、`launcher.py`、`container.py`、`worker.py` | 转换任务与下载、环境探测、产物准备与发布、容器执行、模型导出与编译 |
| `install.sh`、`board/` | 系统服务安装、依赖约束、运行自检 |

本地运行 `ruff check zero3/web` 和 `python -m unittest discover -s zero3/web/tests -v`。集成测试覆盖真实 CPU 推理、目录部分失败、批测期间停止保护、两级删除、错误历史及板端代理通信。Linux 验收工作流使用仓库生成的微型卷积模型，分别对 ONNX 和 RKNN 提交真实转换并下载产物，运行记录提供可复测的示例。NPU 推理需要在装有驱动的 RK3566 硬件上验收。[查看验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/workflows/verify.yml)
