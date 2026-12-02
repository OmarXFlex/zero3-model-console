"""Conversion entry point for the offline worker container."""

import argparse
import importlib.util
import json
import shutil
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path


def check_single_onnx(path):
    """Validate the graph without following external tensor locations."""
    import onnx

    graph = onnx.load(path, load_external_data=False)
    messages = [graph]
    while messages:
        msg = messages.pop()
        if isinstance(msg, onnx.TensorProto):
            if msg.external_data or msg.data_location == onnx.TensorProto.EXTERNAL:
                raise ValueError("需要单文件 ONNX。请将外部张量数据合并到 .onnx 后重试。")
            continue
        for descriptor, value in msg.ListFields():
            if descriptor.type == descriptor.TYPE_MESSAGE:
                repeated = (
                    descriptor.is_repeated
                    if hasattr(descriptor, "is_repeated")
                    else descriptor.label == descriptor.LABEL_REPEATED
                )
                if repeated:
                    messages.extend(value)
                else:
                    messages.append(value)
    onnx.checker.check_model(graph)


def read_model_package(source):
    spec = importlib.util.spec_from_file_location("submitted_model", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    for name in ("build_model", "example_inputs"):
        if not callable(getattr(module, name, None)):
            raise ValueError(f"model.py 必须定义 {name}(config)。")
    names = getattr(module, "OUTPUT_NAMES", None)
    if (
        not isinstance(names, (list, tuple))
        or not names
        or not all(isinstance(n, str) and n for n in names)
    ):
        raise ValueError("OUTPUT_NAMES 需要一个非空的输出名称列表。")
    if len(names) != len(set(names)):
        raise ValueError("OUTPUT_NAMES 中的名称必须唯一。")
    return module


def prepare_inputs(module, config, sample):
    import numpy as np
    import torch

    examples = module.example_inputs(config)
    if not isinstance(examples, Mapping) or not examples:
        raise ValueError("example_inputs(config) 需要返回非空的命名张量字典。")
    if not all(isinstance(k, str) and k and torch.is_tensor(v) for k, v in examples.items()):
        raise ValueError("样例输入需要使用字符串名称和 PyTorch 张量。")
    if not sample.exists():
        return {k: v.detach().cpu().contiguous() for k, v in examples.items()}
    with np.load(sample, allow_pickle=False) as arrays:
        if set(arrays.files) != set(examples) or len(arrays.files) != len(examples):
            raise ValueError(f"样例 NPZ 必须包含这些输入名 {list(examples)}。")
        return {k: torch.from_numpy(np.array(arrays[k], copy=True, order="C")) for k in examples}


def ordered_outputs(result, names):
    import torch

    if isinstance(result, Mapping):
        if set(result) != set(names):
            raise ValueError("forward 返回字典时，其键必须与 OUTPUT_NAMES 完全一致。")
        items = tuple(result[n] for n in names)
    elif isinstance(result, (list, tuple)):
        items = tuple(result)
    else:
        items = (result,)
    if len(items) != len(names) or not all(torch.is_tensor(v) for v in items):
        raise ValueError("forward 的张量输出数量必须与 OUTPUT_NAMES 一致。")
    return items


def export_onnx(inputs_dir, path):
    import numpy as np
    import onnxruntime as ort
    import torch

    config = json.loads((inputs_dir / "config.json").read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("模型配置必须是 JSON 对象。")
    module = read_model_package(inputs_dir / "model.py")
    model = module.build_model(config)
    if not isinstance(model, torch.nn.Module):
        raise ValueError("build_model(config) 必须返回 torch.nn.Module。")
    state = torch.load(inputs_dir / "weights.pth", map_location="cpu", weights_only=True)
    if not isinstance(state, Mapping):
        raise ValueError("权重必须是 PyTorch state_dict 或包含 state_dict 的字典。")
    for key in ("state_dict", "model_state_dict"):
        if isinstance(state.get(key), Mapping):
            state = state[key]
            break
    model.cpu().load_state_dict(state, strict=True)
    model.eval()
    names = list(module.OUTPUT_NAMES)
    inputs = prepare_inputs(module, config, inputs_dir / "sample.npz")

    class Exportable(torch.nn.Module):
        def __init__(self, network):
            super().__init__()
            self.network = network

        def forward(self, *args):
            return ordered_outputs(self.network(*args), names)

    wrapper = Exportable(model).eval()
    args = tuple(inputs.values())
    with torch.inference_mode():
        expected = tuple(
            t.detach().cpu().numpy().copy() for t in wrapper(*(arg.clone() for arg in args))
        )
        torch.onnx.export(
            wrapper,
            tuple(arg.clone() for arg in args),
            str(path),
            input_names=list(inputs),
            output_names=names,
            opset_version=17,
            dynamo=False,
            external_data=False,
            dynamic_axes=getattr(module, "DYNAMIC_AXES", None),
        )
    check_single_onnx(path)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(
        str(path), sess_options=options, providers=["CPUExecutionProvider"]
    )
    if [v.name for v in session.get_inputs()] != list(inputs) or [
        v.name for v in session.get_outputs()
    ] != names:
        raise ValueError("导出图的输入输出张量名称与 model.py 不一致，请检查未使用的输入或重复的张量名称。")
    outputs = session.run(names, {k: v.numpy() for k, v in inputs.items()})
    for name, before, after in zip(names, expected, outputs):
        if before.shape != after.shape or before.dtype != after.dtype:
            raise ValueError(f"输出 {name} 的形状或数据类型与 PyTorch 不一致。")
        if np.issubdtype(before.dtype, np.inexact):
            if not np.isfinite(before).all() or not np.isfinite(after).all():
                raise ValueError(f"输出 {name} 的样例结果含有非有限数值。")
            np.testing.assert_allclose(after, before, rtol=1e-4, atol=1e-5, err_msg=name)
        else:
            np.testing.assert_array_equal(after, before, err_msg=name)


def compile_rknn(inputs_dir, path):
    from rknn.api import RKNN

    source = inputs_dir / "input.onnx"
    check_single_onnx(source)
    toolkit = RKNN(verbose=False)
    try:
        rc = toolkit.config(target_platform="rk3566")
        if rc not in (None, 0):
            raise ValueError(f"RK3566 编译配置失败（状态 {rc}）。")
        rc = toolkit.load_onnx(model=str(source))
        if rc != 0:
            raise ValueError(f"RKNN-Toolkit2 加载 ONNX 失败（状态 {rc}）。")
        rc = toolkit.build(do_quantization=False)
        if rc != 0:
            raise ValueError(f"RK3566 编译失败（状态 {rc}），请检查算子和输入形状。")
        rc = toolkit.export_rknn(str(path))
        if rc != 0:
            raise ValueError(f"导出 RKNN 失败（状态 {rc}）。")
    finally:
        toolkit.release()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["onnx", "rknn"])
    parser.add_argument("--input", type=Path, default=Path("/inputs"))
    parser.add_argument("--output", type=Path, default=Path("/output"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        name = "output." + args.stage
        artifact = Path(tmp) / name
        if args.stage == "onnx":
            export_onnx(args.input, artifact)
        else:
            compile_rknn(args.input, artifact)
        if not artifact.is_file() or not artifact.stat().st_size:
            raise ValueError(f"转换器没有生成有效的 {name} 文件。")
        shutil.copyfile(artifact, args.output / name)
        print(f"已生成 {name}，共 {artifact.stat().st_size} 字节。", flush=True)


if __name__ == "__main__":
    main()
