# ZERO 3W 模型部署台

在一个网页里转换、部署和切换 Radxa ZERO 3W 上的模型，并查看原始推理结果。CPU 运行 ONNX，RK3566 NPU 运行 RKNN。

[使用手册](docs/user-guide.md) · [一页看懂部署原理](docs/how-it-works.md) · [系统架构](docs/architecture.md) · [v0.3.0 安装包与示例](https://github.com/OmarXFlex/zero3-model-console/releases/tag/v0.3.0)

## 新板一键安装

在已装好 64 位 Radxa OS Bookworm KDE B1 的板上执行以下命令，安装或更新到当前主分支。默认包含转换镜像，仅需推理可在最后一行加 `--runtime-only`。

```bash
release=https://github.com/OmarXFlex/zero3-model-console/releases/download/v0.3.0
curl -fsSL --retry 3 "$release/install.sh" -o install-zero3-console.sh &&
  sudo env ZERO_CONSOLE_REF=refs/heads/main bash install-zero3-console.sh
```

在同一局域网打开 `http://板子IP:8765/`，用 `admin` 登录。在板上查看密码。

```bash
sudo grep '^ZERO_WEB_PASSWORD=' /etc/zero3-model-console.env
```

## 一键更新并自检 NPU

```bash
curl -fsSL --retry 3 https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/main/zero3/web/board/update-and-check-npu.sh -o update-and-check-npu.sh && sudo bash update-and-check-npu.sh
```

### 资源占用

以下数据采自 ARM64 验收的 Bookworm KDE B1 用户空间。实际用量随模型、输入和并发变化。[实测日志](https://github.com/OmarXFlex/zero3-model-console/actions/runs/47031756907/job/143998052833)

| 项目 | 实测值或默认限制 |
| --- | --- |
| 服务内存（RSS） | 空载约 **66 MiB**，运行一个小型 ONNX 卷积样例后约 **87 MiB**。 |
| 安装空间 | 部署台与 Python 环境约 **336 MiB**，Docker 报告的转换镜像约 **1.81 GiB**。系统、Docker 引擎、构建缓存与用户数据另计。 |
| CPU 与转换 | 每个 ONNX 会话默认 1 个算子内线程。一次运行 1 个转换容器，最多用 2 核，默认内存上限约为可用内存的 70%（最高 4 GiB）。 |
| 任务磁盘余量 | 默认留出 512 MiB，上传前另为输入和产物预留空间。 |

1–2 GB 机型可优先用安装脚本的 `--runtime-only` 模式，在电脑转换后再上传模型。[ZERO 3W 规格](https://docs.radxa.com/en/zero/zero3)

### ZERO 3W 硬件

板卡接口、RK3566 芯片架构和板级硬件框图。[查看硬件参考 PDF](output/pdf/zero3w-hardware-reference.pdf)
