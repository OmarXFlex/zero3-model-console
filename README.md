<h1 align="center">ZERO 3W 模型部署台</h1>

<p align="center">
  <img src="https://img.shields.io/badge/ZERO_3W-RK3566-0969da?style=plastic" alt="ZERO 3W · RK3566">
  <img src="https://img.shields.io/badge/OS-Bookworm_B1-267249?style=plastic" alt="OS · Bookworm B1">
  <img src="https://img.shields.io/badge/CPU-ONNX_Runtime-594299?style=plastic" alt="CPU · ONNX Runtime">
  <img src="https://img.shields.io/badge/NPU-RKNN_Lite2-ab4800?style=plastic" alt="NPU · RKNN Lite2">
</p>

<h3 align="center">在浏览器中转换、部署和切换模型，查看原始推理输入与输出。</h3>

<p align="center">
  <a href="docs/user-guide.md">使用手册</a> ·
  <a href="docs/how-it-works.md">一页看懂部署原理</a> ·
  <a href="docs/architecture.md">系统架构</a> ·
  <a href="https://github.com/OmarXFlex/zero3-model-console/releases/tag/v0.4.0">v0.4.0 安装包与示例</a> ·
  <a href="https://docs.radxa.com/en/zero/zero3">ZERO 3W 规格</a> ·
  <a href="output/pdf/zero3w-hardware-reference.pdf" title="板卡接口、RK3566 芯片架构和板级硬件框图">硬件参考 PDF</a>
</p>

<p align="center">
  <img src="docs/images/zero3w-console-banner.png" alt="ZERO 3W 模型部署流程，展示 ONNX 的 CPU 推理和 RKNN 的 NPU 推理" width="880"><br>
  <em>模型部署流程示意图</em>
</p>

## 新板一键安装

在已装好 64 位 Radxa OS Bookworm KDE B1 的板上执行，安装或更新到当前主分支。默认包含转换镜像。

```bash
release=https://github.com/OmarXFlex/zero3-model-console/releases/download/v0.4.0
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

## 资源占用

| 服务内存（RSS） | 磁盘空间 |
| --- | --- |
| **66 MiB** 空载 | **336 MiB** 部署台及 Python 环境 |
| **87 MiB** CPU 推理后 | **1.81 GiB** 转换镜像 |

ARM64 CI 在 Bookworm KDE B1 用户空间运行小型 ONNX 卷积模型，表中为近似值。[实测日志](https://github.com/OmarXFlex/zero3-model-console/actions/runs/47031756907/job/143998052833)

**1–2 GB 板卡**可在安装命令末尾加 `--runtime-only`，在电脑上转换模型。

<details>
<summary>查看默认资源限制与磁盘统计范围</summary>

- 服务内存随模型、输入和并发数变化。ONNX 每个会话默认使用 1 个算子内线程。
- 转换一次运行 1 个任务，最多使用 2 核。内存上限约为可用内存的 70%，最高 4 GiB。
- 任务盘预留 512 MiB，另为上传文件和转换产物预留空间。
- 镜像大小取自 Docker。系统、Docker 引擎、构建缓存和用户数据另计。

</details>

## 后续更新计划（Roadmap）

- [ ] **操作流程测试与优化**
  - 开展系统功能测试与用户操作便捷性测试。
  - 优化模型上传、转换、部署、切换及推理测试的完整操作流程。
  - 简化操作步骤，完善异常提示与操作引导，降低系统使用门槛。

- [ ] **Web 界面重新设计**
  - 重新设计系统整体 UI/UX，统一视觉风格与交互规范。
  - 优化页面布局、功能模块划分及信息展示层级。
  - 完善模型管理、设备状态、推理性能及测试结果的可视化展示。
  - 提升系统界面的美观性、易用性与交互体验，打造简洁、专业的边缘 AI 模型部署平台。
