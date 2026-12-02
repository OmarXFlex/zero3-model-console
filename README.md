# ZERO 3W 模型部署台

在 Radxa ZERO 3W 上用浏览器管理多个模型版本，部署时选择 ONNX Runtime CPU 或 RK3566 NPU。管理台提供模型仓库、部署总览、模型调试、模型转换、日志管理和设备管理。

## 新板一键安装

在已经联网并能正常启动的 64 位 Radxa OS 或 Debian 系统上执行下面一行。推荐 Debian 12 / Radxa OS Bookworm，安装器使用 systemd、APT 和 Python 3.9–3.12。首次完整安装会下载 Python 依赖并构建两个 Docker 转换镜像，请为镜像和模型留出数 GB 空间。

```bash
curl -fsSL --retry 3 https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/main/zero3/web/install.sh -o install-zero3-console.sh && sudo bash install-zero3-console.sh
```

安装器启动系统服务，运行真实 ONNX CPU 数值自检，再检查登录后的设备接口。随后构建 PyTorch → ONNX 和 ONNX → RKNN 镜像。任何一步失败都会返回非零状态，终端会保留出错的步骤。重新运行同一命令可继续安装或更新，已有模型、日志、数据集和密码会保留。推理实例重启后可以在部署总览重新启动。

在同一局域网打开安装器输出的 `http://板子IP:8765/`。用户名为 `admin`，密码由每台设备第一次安装时随机生成，在板子上用下面的命令查看。

```bash
sudo grep '^ZERO_WEB_PASSWORD=' /etc/zero3-model-console.env
```

板子只承担推理时可使用 `sudo bash install-zero3-console.sh --runtime-only`。此模式运行仓库、部署、调试、批测、日志管理和设备页，可直接导入在其他机器编译好的 RKNN。完整安装使用 Docker 在独立容器内运行粘贴的代码，服务账户因此需要本机 Docker 访问权。

### 启用 RK3566 NPU

安装器在检测到 RK3566 时尝试安装 Radxa 的 `rknpu2-rk356x` 和相应 Lite2 Python 运行库。设备页列出当前实际可用的后端。若板卡仅显示 CPU，在板上打开 `sudo rsetup`，依次选择 **Overlays → Manage overlays → Enable NPU**，然后重启。运行 RKNN 还取决于板卡驱动、运行库版本以及模型对 RK3566 的算子支持。[Radxa 板端安装说明](https://docs.radxa.com/en/zero/zero3/app-development/ai/rknn-install)

## 第一次部署与调试

1. **模型仓库**。选择「导入模型」，填写名称和版本，可上传图标及 SVG 结构图。CPU 入口接收单文件 `.onnx`，NPU 入口接收为 RK3566 编译的 `.rknn`。同一名称和版本可各保存一份，图标按模型共享，架构图按版本保存。
2. **部署总览**。在仓库点「部署」并选择后端，然后在部署总览点「启动」。运行中、已停止、启动失败和设备失联都有对应状态。运行中切换后端时先停止会话。
3. **模型调试**。选择版本后同步显示其结构图。上传一个 `.npy` 文件，或上传以各输入端口名为键的 `.npz`。页面绘制模型实际收到和返回的原始张量，显示名称、类型、形状与数值。多维张量可以指定轴和其他轴的坐标。为限制板端传输量，每个张量默认返回存储顺序的前 512 个元素，切片超出范围时会显示提示。
4. **数据集测试**。把样本放进管理服务主机的 `/var/lib/zero3-model-console/datasets`，在调试页填写该目录、子目录或样本文件的本机路径。目录会递归读取 `.npy` 和 `.npz`。结果给出推理成功数、失败数和首个成功样本的原始张量，可下载逐样本 JSONL 报告。推理成功数表示文件通过了模型推理，如需计算识别准确率还需要标签。
5. **删除和日志**。部署总览的「删除」可停止并移除实例。仓库的「删除」移除选定版本及平台托管的模型文件，有实例引用时会提示先移除实例。日志按模型、版本、阶段、级别和关键词查询，保留部署、推理、调试、转换和批测的错误。

### 两个 JSON 输入框怎么填

| 位置 | 何时需要 | 内容 |
| --- | --- | --- |
| 模型转换中的构造参数 | `model.py` 用参数决定网络宽度、类别数等时填写。代码自带默认值时保留 `{}`。 | JSON 传给 `build_model(config)` 和 `example_inputs(config)`。模板示例为 `{"features": 4, "classes": 3}`，键由粘贴的代码决定。可选 NPZ 用真实样本替代导出时的示例张量。 |
| 导入 RKNN 时的端口规范 | 单独导入 RKNN 时提供。同版本已有 ONNX 且端口一致时可复用。 | 按编译顺序填写输入和输出的名称、`dtype`、`shape`。量化类型或布局变化时按实际 RKNN 接口覆盖，可为输入填写 `layout`。 |

例如，一个名为 `iq` 的二维输入与一个包含 11 个原始值的输出可以这样描述。

```json
{
  "inputs": [{"name": "iq", "dtype": "float32", "shape": [128, 2]}],
  "outputs": [{"name": "modulation_logits", "dtype": "float32", "shape": [11]}]
}
```

## 两步模型转换

1. **PyTorch → ONNX**。页面提供可下载的 `model.py` 模板和填写规范。粘贴模型代码，上传与网络结构匹配的 `.pt` 或 `.pth` `state_dict`。`build_model(config)` 返回模型，`example_inputs(config)` 返回按 `forward` 参数顺序排列的命名张量，`OUTPUT_NAMES` 声明输出名。转换器严格加载参数，以推理模式导出 opset 17，并用 ONNX Runtime 核对示例输出。成功后可单独下载 ONNX。
2. **ONNX → RKNN**。选择第一步的成功任务、仓库里已有的 ONNX，或上传 ONNX 文件，调用 RKNN-Toolkit2 针对 RK3566 编译。默认使用非量化编译。成功后可单独下载 RKNN，随后在同版本的 NPU 入口导入。编译失败时，第一步的 ONNX 仍可以下载。转换记录会展示具体错误。[Rockchip 工具链](https://github.com/airockchip/rknn-toolkit2)

## 在电脑上运行

在克隆的项目根目录用 Python 3.10–3.12 安装依赖，运行下面的命令。默认只监听本机，数据保存在当前目录的 `.zero-web/`。Windows 可改用 `py -3.12 -m venv .venv`，通过 `.venv\Scripts\python.exe -m pip install -r zero3/web/requirements.txt` 安装，再双击 `model-web.cmd`。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r zero3/web/requirements.txt
.venv/bin/python -m zero3.web --dataset-root /path/to/existing/datasets
```

打开 [本机部署台](http://127.0.0.1:8765/)。电脑也要执行两步转换时，须安装支持 Linux 容器的 Docker，在项目根目录构建两个镜像。

```sh
docker build -t zero3-web-onnx:1 -f zero3/web/conversion/Dockerfile.onnx zero3/web/conversion
docker build -t zero3-web-rknn:1 -f zero3/web/conversion/Dockerfile.rknn zero3/web/conversion
```

## 运行维护

```sh
systemctl status zero3-model-console
sudo journalctl -u zero3-model-console -n 60
sudo systemctl restart zero3-model-console
```

数据目录由 `/etc/zero3-model-console.env` 中的 `ZERO_WEB_HOME` 和 `ZERO_DATASET_ROOT` 控制。更换数据根目录后，应保证账户 `zero3-console` 有读取权限，然后重启服务。登录密码存放在同一份仅 root 可读的文件中。局域网以外访问宜通过 SSH 隧道或 HTTPS 反向代理。

较大模型可以在内存更多的 Linux 工作站上编译，再把生成的 RKNN 导入板子。分离管理端与推理端时，在板端设置 `ZERO_AGENT_TOKEN` 后运行 `python -m zero3.web --agent --host 127.0.0.1 --port 8766`，在管理机执行 `ssh -N -L 18766:127.0.0.1:8766 用户名@板子地址`。管理机设置 `ZERO_AGENT_URL=http://127.0.0.1:18766` 和相同的 `ZERO_AGENT_TOKEN` 后启动服务，数据集路径始终由管理机解析。

## 工程结构与验证

| 路径 | 职责 |
| --- | --- |
| `zero3/web/static/js/pages`、`components` | 六个页面、上传表单、任务状态和张量绘图 |
| `api.py`、`config.py` | HTTP 路由、身份校验、配置 |
| `storage.py`、`registry.py` | SQLite 元数据、图标、架构图和模型版本 |
| `deployments.py`、`target.py`、`agent.py` | 实例启停、本机与板端通信 |
| `edge_runtime/` | 命名张量、数据集读取、CPU / NPU 会话 |
| `tasks.py`、`conversion/` | 后台作业、两步转换、产物及报告 |
| `install.sh`、`board/` | 系统服务安装、依赖约束、运行自检 |

本地运行 `python -m unittest discover -s zero3/web/tests -v`。集成测试覆盖真实 CPU 推理、目录部分失败、批测期间停止保护、两级删除、错误历史及板端代理通信。Linux 验收工作流使用仓库生成的微型卷积模型，分别对 ONNX 和 RKNN 提交真实转换并下载产物，运行记录提供可复测的示例。NPU 推理需要在装有驱动的 RK3566 硬件上验收。[查看验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/workflows/verify.yml)
