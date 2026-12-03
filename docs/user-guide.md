# 使用手册

[安装与登录](../README.md#新板一键安装) · [下载单页 PDF](../output/pdf/zero3w-user-guide.pdf)

## 跑通第一个模型

[下载卷积示例 ZIP](https://github.com/OmarXFlex/zero3-model-console/releases/download/v0.4.0/conv-demo-rk3566.zip) 并解压。

1. **模型仓库** →「导入模型」。填名称和版本，选 CPU，上传 `check.onnx`。
2. 在模型卡点「部署」，到**部署总览**点「启动」，确认状态为「运行中」。
3. 在**模型调试**选中该模型，上传 `sample.npz`，点「运行单样本」。

**核对输出**　张量 `y` 的形状为 `[1, 1, 4, 4]`，首值 `-1`，末值 `6.5`。

<details>
<summary>查看调试截图</summary>

![示例模型的原始输入和输出](images/debug-values.png)

</details>

## 常用操作

| 我想做什么 | 怎么做 |
| --- | --- |
| 用 NPU 推理 | 模型仓库选 NPU，上传为 RK3566 编译的 `.rknn`。从源 ONNX 读取或手填张量规格，按编译结果核对顺序、类型、形状和布局。 |
| 转换权重 | 模型转换中按模板粘贴 `model.py`，上传 PyTorch `state_dict`。先导出 ONNX，再按需编译 RKNN，两步均可下载。 |
| 对照结构图看数值 | 导入时上传 SVG 结构图，在模型调试中按轴查看原始张量。 |
| 批测本地数据 | 模型调试中多选 `.npy` / `.npz` 或选择文件夹。多输入用张量名作为 `.npz` 的键。完成后下载 JSONL 报告。 |
| 定位错误 | 日志管理中按模型、阶段和错误级别筛选。 |
| 删除模型版本 | 在部署总览删除实例，运行中选「停止并删除」。再到模型仓库删除版本。 |

<details>
<summary>在板上验证 NPU</summary>

在设备管理确认 NPU 可用，将示例解压到 `/tmp/model-example-ARM64`。[板卡配置](https://docs.radxa.com/en/zero/zero3/app-development/ai/rknn-install)

```bash
cd /opt/zero3-model-console/current
sudo -u zero3-console ./venv/bin/python -m zero3.web.board.verify npu --fixtures /tmp/model-example-ARM64
```

</details>
