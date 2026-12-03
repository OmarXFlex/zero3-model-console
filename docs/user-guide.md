# ZERO 3W 模型部署台使用手册

在已装好 **64 位 Radxa OS Bookworm KDE B1** 的 ZERO 3W 上安装，用同一局域网的电脑打开管理台。[离线 PDF](../output/pdf/zero3w-user-guide.pdf)

## 1. 安装并登录

在板子终端执行。默认安装管理服务和一个支持两步转换的镜像。板子只做推理时，在最后一行末尾加 `--runtime-only`。

```bash
release=https://github.com/OmarXFlex/zero3-model-console/releases/download/v0.3.0
curl -fsSL --retry 3 "$release/install.sh" -o install-zero3-console.sh &&
  sudo bash install-zero3-console.sh
```

打开终端显示的 `http://板子IP:8765/`，用户名为 `admin`。在板上查看首次生成的密码。

```bash
sudo grep '^ZERO_WEB_PASSWORD=' /etc/zero3-model-console.env
```

## 2. 用示例验证安装

下载并解压卷积示例，然后完成三步。[下载示例 ZIP](https://github.com/OmarXFlex/zero3-model-console/releases/download/v0.3.0/conv-demo-rk3566.zip)

1. **模型仓库** →「导入模型」，填名称和版本，选 CPU，上传 `check.onnx`。
2. 在模型卡点「部署」，到**部署总览**点「启动」，等待状态变为「运行中」。
3. 在**模型调试**上传 `sample.npz`，点「运行单样本」。原始输出共 16 个值，第一个为 `-1`，最后一个为 `6.5`。

![示例的实际输入与输出，输入从 0 到 15，输出从 −1 到 6.5](images/debug-values.png)

## 3. 接入自己的模型

| 手里的文件 | 在哪里操作 | 怎么做 |
| --- | --- | --- |
| 单文件 ONNX | 模型仓库 → CPU | 上传 `.onnx`，系统读取输入、输出张量。 |
| 为 RK3566 编译的 RKNN | 模型仓库 → NPU | 上传 `.rknn`。可从源 ONNX 读取张量声明，也可手填。按实际编译结果确认顺序、类型、形状和布局。 |
| PyTorch 模型与权重 | 模型转换 | 按页面模板粘贴 `model.py`，上传匹配的 `state_dict`。第一步导出并下载 ONNX，第二步按需编译并下载 RKNN。 |

同一版本可关联 CPU 和 NPU 文件。图标和 SVG 结构图可在导入时上传。启动时选择可用后端，调试时会显示该版本的结构图。

## 4. 批测与排错

- **测试多个样本**。在「模型调试」从电脑多选文件或选择文件夹。单输入用 `.npy` 或 `.npz`，多输入用张量名作为 `.npz` 的键。完成后可下载逐样本 JSONL 报告。
- **定位失败**。在「日志管理」按模型和阶段查错误。若 NPU 无法启动，先在「设备管理」确认后端，再用示例验证驱动和运行库。[真板自检命令](../README.md#启用-rk3566-npu)
- **释放资源**。暂停推理点「停止」。要删除模型，先在部署总览删除实例，再在模型仓库删除对应版本。
