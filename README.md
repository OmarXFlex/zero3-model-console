# ZERO 3W 模型部署台

在浏览器里管理 Radxa ZERO 3W 上的模型。CPU 运行 ONNX，RK3566 NPU 运行 RKNN。可以启停多个模型、查看原始输入输出、从本机选择文件批量测试，并按模型查询错误日志。

## 新板一键安装

在已装好 64 位 Radxa OS Bookworm KDE B1 的板上联网执行。脚本安装管理台和一个转换镜像。只需要推理时，可在最后一行末尾加 `--runtime-only`。

```bash
ref=refs/heads/release/v0.3.0
repo=https://raw.githubusercontent.com/OmarXFlex/zero3-model-console
curl -fsSL --retry 3 "$repo/$ref/zero3/web/install.sh" -o install-zero3-console.sh &&
  sudo env ZERO_CONSOLE_REF="$ref" bash install-zero3-console.sh
```

在同一局域网打开终端显示的 `http://板子IP:8765/`，使用 `admin` 登录。在板上执行以下命令查看密码。

```bash
sudo grep '^ZERO_WEB_PASSWORD=' /etc/zero3-model-console.env
```

## 跑通第一个模型

下载并解压卷积示例，然后用 CPU 完成第一次推理。[下载示例 ZIP](https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/refs/heads/release/v0.3.0/docs/examples/conv-demo-rk3566.zip)

1. 在**模型仓库**点「导入模型」，填写名称和版本，选择 CPU 并上传 `check.onnx`。
2. 在模型卡上点「部署」，到**部署总览**点「启动」，等待状态变为「运行中」。
3. 在**模型调试**上传 `sample.npz`，点「运行单样本」。展开原始输出，第一个值应为 `-1`，最后一个值应为 `6.5`。

如果手里是 PyTorch 权重，在**模型转换**粘贴 `model.py` 并上传权重。先导出 ONNX，再按需编译为 RKNN，两步产物都可单独下载。

## 文档

| 内容 | 在线阅读 | 离线下载 |
| --- | --- | --- |
| 导入、部署、调试与转换 | [图文使用指南](docs/user-guide.md) | [使用指南 PDF](https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/main/output/pdf/zero3w-user-guide.pdf) |
| 模块职责、数据存储与恢复 | [系统架构手册](docs/architecture.md) | [架构手册 PDF](https://raw.githubusercontent.com/OmarXFlex/zero3-model-console/main/output/pdf/zero3w-architecture.pdf) |

## 运行维护

管理台启动失败时，在板上运行 `sudo journalctl -u zero3-model-console -n 60` 查看服务日志。

<details>
<summary>管理台和推理板分开部署（SSH 转发）</summary>

在推理板设置环境变量 `ZERO_AGENT_TOKEN`，然后启动代理。

```bash
cd /opt/zero3-model-console/current
./venv/bin/python -m zero3.web --agent --data-dir ~/.zero3-agent
```

在管理机运行 `ssh -N -L 18766:127.0.0.1:8766 用户名@板子IP` 并保持连接。在另一个终端设置 `ZERO_AGENT_URL=http://127.0.0.1:18766` 和相同的 `ZERO_AGENT_TOKEN`，再启动管理台。

</details>

### 启用 RK3566 NPU

在**设备管理**查看 NPU 是否可用。若只显示 CPU，按板卡说明启用 NPU 并重启。将示例解压到板上的 `/tmp/model-example-ARM64` 后，可用下面的命令验证实际推理输出。[Radxa 配置说明](https://docs.radxa.com/en/zero/zero3/app-development/ai/rknn-install)

```bash
cd /opt/zero3-model-console/current
sudo -u zero3-console ./venv/bin/python -m zero3.web.board.verify npu --fixtures /tmp/model-example-ARM64
```
