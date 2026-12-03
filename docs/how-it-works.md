# 在 ZERO 3W 上切换模型

在同一网页选择模型版本、启动 CPU 或 NPU 推理，并用本地样本查看原始输出。

## 换模型时省了哪几步？

手工换模型要找权重、改脚本、核对输入形状。部署台按版本保存模型文件、推理后端和张量规格，选中版本就能启动。

## 不同网络为什么能共用部署流程？

ONNX 保存计算图和权重。部署台按名称、类型和形状传入张量，由运行库执行图中的运算。

| 运行位置 | 导入什么文件 | 板上运行库 |
| --- | --- | --- |
| CPU | `.onnx` | ONNX Runtime |
| NPU | 为 RK3566 编译的 `.rknn` | RKNN-Toolkit-Lite2 |

**模型转换**　用 `model.py` 和 PyTorch 权重导出 ONNX。兼容的 ONNX 可再编译成 RKNN，两步均可下载。[转换路径图](images/model-backends.svg)

**1×1 卷积**　权重 `0.5`，偏置 `-1`。输入元素 `4`，输出为 `4 × 0.5 − 1 = 1`。[ONNX 结构图](images/onnx-conv-graph.svg)

## 一次推理怎样运行？

![启动所选模型后，推理实例校验本地样本。单样本返回原始输入、输出和耗时，批测生成逐文件报告。](images/inference-data-flow.svg)

单输入可用 `.npy`，多输入按张量名保存为 `.npz`。批测时，在浏览器中多选本地文件或选择文件夹。

<a id="项目文件索引"></a>

[动手跑一个模型](user-guide.md) · [按文件查源码](file-index.md) · [下载单页 PDF](../output/pdf/zero3w-how-it-works.pdf)
