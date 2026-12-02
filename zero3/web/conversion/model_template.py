"""model.py 模板。实现自己的网络后，上传与该结构匹配的 PyTorch state_dict。

build_model(config) 返回 CPU 上的 nn.Module。
example_inputs(config) 返回按 forward 位置参数顺序排列的命名张量。
OUTPUT_NAMES 按 forward 的输出顺序命名。输出可以是张量、平坦的多个张量，
或使用这些名字作为键的张量字典。
默认按样例尺寸导出。可选 DYNAMIC_AXES 指明 ONNX 的动态维度，
RK3566 编译时仍需使用工具链支持的形状。
"""

import torch
from torch import nn

OUTPUT_NAMES = ["scores"]
# DYNAMIC_AXES = {"features": {0: "batch"}, "scores": {0: "batch"}}


class Classifier(nn.Module):
    def __init__(self, features, classes):
        super().__init__()
        self.classifier = nn.Linear(features, classes)

    def forward(self, features):
        return self.classifier(features)


def build_model(config):
    return Classifier(config.get("features", 4), config.get("classes", 3))


def example_inputs(config):
    return {"features": torch.ones(1, config.get("features", 4), dtype=torch.float32)}
