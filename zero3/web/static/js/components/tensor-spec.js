import { isObject } from "./form-json.js";

export const dtypes = ["float32", "float16", "float64", "uint8", "int8", "int16", "uint16",
  "int32", "uint32", "int64", "uint64", "bool", "complex64", "complex128"];

export function axisText(size) {
  if (size === null || size === -1) return "?";
  if (typeof size === "number") return String(size);
  return /^[\p{L}_][\p{L}\p{N}_.-]*$/u.test(size) && size !== "null" ? size : JSON.stringify(size);
}

export function axisSize(text) {
  const token = text.trim();
  if (["?", "-1", "null"].includes(token)) return null;
  if (/^\d+$/.test(token) && Number.isSafeInteger(Number(token))) return Number(token);
  if (/^[\p{L}_][\p{L}\p{N}_.-]*$/u.test(token)) return token;
  if (token.startsWith('"')) {
    try {
      const symbol = JSON.parse(token);
      if (typeof symbol === "string" && symbol.trim()) return symbol;
    } catch { /* Report the same actionable error for incomplete input. */ }
  }
  throw new Error("每个轴填写一个非负整数、动态维 ? 或符号维名称（如 batch）。");
}

export function shapeText(shape) {
  if (shape == null) return "秩未知";
  return shape.length ? "[" + shape.map(axisText).join(", ") + "]" : "标量 []";
}

function validShape(shape) {
  if (shape === null) return true;
  return Array.isArray(shape) && shape.every(dim =>
    dim === null || (typeof dim === "string" && dim.trim()) || (Number.isSafeInteger(dim) && dim >= -1));
}

export function tensorSpec(value) {
  if (!isObject(value)) throw new Error("张量声明需要包含 inputs 和 outputs。");
  const result = { ...value };
  for (const [key, label] of [["inputs", "输入"], ["outputs", "输出"]]) {
    let tensors = value[key];
    if (isObject(tensors)) tensors = Object.entries(tensors).map(([name, spec]) => {
      if (!isObject(spec)) throw new Error(label + "张量声明应为对象。");
      return { ...spec, name };
    });
    if (!Array.isArray(tensors)) throw new Error("张量声明需要 " + key + " 列表。");
    if (key === "outputs" && !tensors.length) throw new Error("至少需要一个输出张量。");
    const names = new Set();
    for (const [i, spec] of tensors.entries()) {
      const prefix = "第 " + (i + 1) + " 个" + label + "张量";
      if (!isObject(spec) || typeof spec.name !== "string" || !spec.name.trim()) throw new Error(prefix + "需要名称。");
      if (names.has(spec.name)) throw new Error(label + "张量名 " + spec.name + " 重复。");
      names.add(spec.name);
      if (typeof spec.dtype !== "string" || !spec.dtype.trim()) throw new Error(prefix + "需要数据类型。");
      if (!validShape(spec.shape)) {
        throw new Error(prefix + "的形状应为轴长度列表，标量用 []，秩未知用 null。");
      }
      if (key === "inputs" && spec.layout !== undefined && !["nchw", "nhwc"].includes(String(spec.layout).toLowerCase())) {
        throw new Error(prefix + "的输入布局可选 NCHW 或 NHWC，使用默认布局时省略 layout。");
      }
    }
    result[key] = tensors;
  }
  return result;
}
