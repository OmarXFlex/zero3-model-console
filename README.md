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

### ZERO 3W 硬件

**板卡与接口**　USB-C、microSD、40 针 GPIO 等接口的位置。

![Radxa ZERO 3W 正反面与接口标注](docs/images/zero3w-board-interfaces.png)

**RK3566 芯片架构**　四核 Cortex-A55、NPU 和多媒体处理模块。

![Rockchip RK3566 系统架构框图](docs/images/rk3566-soc-block-diagram.png)

**板级硬件框图**　RK3566 与供电、存储及外设的连接。

![Radxa ZERO 3W 板级硬件参考框图](docs/images/zero3w-board-block-diagram.png)
