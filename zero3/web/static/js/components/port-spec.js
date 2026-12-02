import { isObject } from "./form-json.js";

export const dtypes = ["float32", "float16", "float64", "uint8", "int8", "int16", "uint16",
  "int32", "uint32", "int64", "uint64", "bool", "complex64", "complex128"];

export function dimensionLabel(dim) {
  if (dim === null) return "?";
  if (typeof dim === "number") return String(dim);
  return /^[\p{L}_][\p{L}\p{N}_.-]*$/u.test(dim) && dim !== "null" ? dim : JSON.stringify(dim);
}

export function readDimensions(text) {
  const source = text.trim();
  const error = () => new Error("各轴长度应为非负整数、符号名或 ?，多个轴用逗号分隔。");
  if (!source) throw error();
  const token = /\s*("(?:\\.|[^"\\])*"|[^"，,]*?)\s*([,，]|$)/gy;
  const dimensions = [];
  while (token.lastIndex < source.length) {
    const match = token.exec(source);
    if (!match || !match[1] || (match[2] && token.lastIndex === source.length)) throw error();
    const raw = match[1].trim();
    if (raw.startsWith('"')) {
      let symbol;
      try { symbol = JSON.parse(raw); } catch { throw error(); }
      if (!symbol.trim()) throw error();
      dimensions.push(symbol);
    } else if (raw === "?" || raw === "null") {
      dimensions.push(null);
    } else if (/^-?\d+$/.test(raw)) {
      const size = Number(raw);
      if (!Number.isSafeInteger(size) || size < -1) throw error();
      dimensions.push(size);
    } else {
      if (!raw || /^[+-]?(?:\d|\.)[\deE+.-]*$/.test(raw) || /[\[\]{}"]/.test(raw)) throw error();
      dimensions.push(raw);
    }
  }
  return dimensions;
}

function validShape(shape) {
  return shape === null || (Array.isArray(shape) && shape.every(dim => dim === null ||
    (typeof dim === "string" && dim.trim()) || (Number.isSafeInteger(dim) && dim >= -1)));
}

export function portSpec(value) {
  if (!isObject(value)) throw new Error("端口规范需要包含 inputs 和 outputs。");
  const result = { ...value };
  for (const [key, label] of [["inputs", "输入"], ["outputs", "输出"]]) {
    let ports = value[key];
    if (isObject(ports)) ports = Object.entries(ports).map(([name, port]) => {
      if (!isObject(port)) throw new Error(label + "端口应为对象。");
      return { ...port, name };
    });
    if (!Array.isArray(ports)) throw new Error("端口规范需要 " + key + " 列表。");
    if (key === "outputs" && !ports.length) throw new Error("至少需要一个输出端口。");
    const names = new Set();
    ports.forEach((port, i) => {
      const prefix = "第 " + (i + 1) + " 个" + label;
      if (!isObject(port) || typeof port.name !== "string" || !port.name.trim()) throw new Error(prefix + "需要端口名。");
      if (names.has(port.name)) throw new Error(label + "端口名 " + port.name + " 重复。");
      names.add(port.name);
      if (typeof port.dtype !== "string" || !port.dtype.trim()) throw new Error(prefix + "需要数据类型。");
      if (!validShape(port.shape)) throw new Error(prefix + "的 shape 应为维度列表、标量 [] 或未知维数 null。");
      if (key === "inputs" && "layout" in port && !["nchw", "nhwc"].includes(String(port.layout).toLowerCase())) {
        throw new Error(prefix + "的输入布局应为 nchw 或 nhwc，使用默认布局时请省略 layout。");
      }
    });
    result[key] = ports;
  }
  return result;
}
