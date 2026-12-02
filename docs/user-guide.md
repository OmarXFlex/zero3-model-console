# ZERO 3W 模型部署台使用指南

需要离线阅读时可打开含示例张量曲线和批测示意的 [PDF 版](../output/pdf/zero3w-user-guide.pdf)。

## 在已装好的板上安装

在已启动的 64 位 Radxa OS Bookworm KDE B1 上，连接网络，在主目录执行下面一行。它安装管理服务和一个转换镜像 `zero3-web-rknn:2`，沿用板上的操作系统和 NPU 驱动。首次安装需要下载依赖和容器基础层，已有匹配的转换镜像会自动复用。

```bash
curl -fsSL --retry 3 https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/refs/heads/release/v0.3.0/zero3/web/install.sh -o install-zero3-console.sh && sudo env ZERO_CONSOLE_REF=refs/heads/release/v0.3.0 bash install-zero3-console.sh
```

1. 等待终端显示管理台地址。在同一局域网的电脑打开 `http://板子IP:8765/`，用户名为 `admin`。在板上运行 `sudo grep '^ZERO_WEB_PASSWORD=' /etc/zero3-model-console.env` 查看初始密码。
2. 打开 **设备管理** 查看 CPU 和 NPU 可用状态，再打开 **模型转换**，点击「检查转换环境」。完整安装后两个步骤都应就绪。若板上只需推理，可在同一版本安装命令末尾加 `--runtime-only` 跳过转换镜像。
3. 第一次试用可下载并解压随本版发布的卷积示例。里面包含同一个模型的 `model.py`、`synthetic.pt`、`sample.npz`、`check.onnx` 和 `check.rknn`。从 CPU 推理、两步转换到真板 NPU 数值检查，都可以用这一组文件。[下载示例 ZIP](https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/refs/heads/release/v0.3.0/docs/examples/conv-demo-rk3566.zip) · [生成该示例的验收记录](https://github.com/OmarXFlex/zero3-model-console/actions/runs/46881547548)

## 导入模型，启动实例

在 **模型仓库 → 导入模型** 填名称和版本，可上传图标和 SVG 结构图。按文件选择 CPU 或 NPU。同一版本可以先导入 CPU 文件，再从「管理文件」补充 NPU 文件。

| 手里的文件 | 选择入口 | 导入时确认 |
| --- | --- | --- |
| 单文件 `.onnx` | CPU · ONNX Runtime | 系统读取输入、输出张量的名称、类型和形状。 |
| 为 RK3566 编译的 `.rknn` | NPU · RKNN Runtime | 复用同版本 ONNX，或选择编译用的源 ONNX。若编译改变了输入布局、形状或类型，按实际推理接口调整。只有 RKNN 时可点「手动定义张量」逐项填写。 |
| `model.py` 和 `.pt` / `.pth` 权重 | 模型转换 | 先导出 ONNX，再按需编译 RKNN。操作见下文。 |

![NPU 导入表单从同版本 ONNX 读取输入 x、输出 y 及张量形状](images/import-tensors.png)

在模型卡点「部署」，选择推理后端并确认。进入 **部署总览**，点「启动」并确认后端，状态变为「运行中」即可调试。切换后端前先停止实例。每个版本各有一个实例，多个版本可以同时部署。

## 调试一个样本，再测试整个数据集

打开 **模型调试**，选择运行中的版本。结构图会随模型切换。单输入可选 `.npy`，多输入用以张量名为键的 `.npz`。用示例的 `sample.npz` 运行「单样本」，展开「查看原始数值」。本例输入是 0 至 15，输出满足 `y = 0.5 × x − 1`，因此首个输出应为 −1，最后一个应为 6.5。

![真实 CPU 推理的输入与输出，两侧分别显示形状、数值范围、曲线和原始值](images/debug-values.png)

「张量视图」可以展开全部预览值，也可选一条轴并固定其余轴的坐标。每个张量默认返回按 C 顺序展开的前 512 个元素，超出预览范围的切片会显示提示。

在「数据集测试」从**打开浏览器的电脑**多选文件，或点「选择文件夹」。每批最多 1,000 个样本、合计 256 MiB。结果按文件统计推理成功和失败数，可下载完整的逐样本 JSONL 报告。下图提交了一个有效样本和一个形状错误的样本。分类准确率需要另外提供标签并比较预测结果。

![本地文件批测结果，一个样本通过、一个失败，下方提供完整报告](images/dataset-test.png)

## 两步转换，分别下载

```mermaid
flowchart LR
    A["粘贴 model.py ＋ 上传权重"] --> B["导出 ONNX"]
    B --> C["下载 ONNX · CPU"]
    B --> D["用于第二步"]
    E["已有 ONNX 文件或仓库版本"] --> F["编译 RK3566 RKNN"]
    D --> F
    F --> G["下载 RKNN · NPU"]
```

1. **模型转换 → 第一步**。可先下载或载入模板。粘贴 `model.py`，上传对应的 PyTorch `state_dict`。代码中 `build_model(config)` 返回网络，`example_inputs(config)` 按 `forward` 顺序返回命名张量，`OUTPUT_NAMES` 声明输出名。模型采用默认构造参数时可以直接提交。成功后点「下载 ONNX」。
2. **第二步**。在成功的 ONNX 任务上点「用于第二步」，或从仓库、电脑选择已有 ONNX。提交后会针对 RK3566 进行非量化编译。成功后点「下载 RKNN」，再到模型仓库导入。若此步失败，已成功导出的 ONNX 仍可下载。

## 看日志、删除模型与排错

| 遇到的情况 | 操作 |
| --- | --- |
| 启动、推理、批测或转换失败 | 打开 **日志管理**，按模型版本、阶段和错误级别筛选。批测报告还会给出失败样本的文件名和原因。 |
| 板上只有 CPU 可选 | 先看 **设备管理**，再在板上按 Radxa 的说明启用 NPU overlay 并重启。用小型 RKNN 做一次数值比对，再测试自己的模型。[板端验收命令](../README.md#启用-rk3566-npu) |
| 想删除一个版本 | 先到 **部署总览** 删除引用它的实例，再到 **模型仓库** 删除版本和托管文件。只想释放运行内存时点「停止」。 |
| 管理页面打不开 | 在板上执行 `systemctl status zero3-model-console` 和 `sudo journalctl -u zero3-model-console -n 60`。用安装器输出的局域网地址和端口访问。 |

[返回项目首页](../README.md) · [查看系统架构](architecture.md)
