import { el, field, select } from "../ui.js";

// NumPy returns a C-order prefix. For any fixed coordinates a line crosses it
// at start, start + step, ... until the next element would be outside it.
export function slicePrefix(shape, values, axis, fixed) {
  if (shape.includes(0)) return { values: [], note: "空张量。" };
  let start = 0n;
  let stride = 1n;
  let step = 1n;
  for (let i = shape.length - 1; i >= 0; i--) {
    if (i === axis) {
      step = stride;
    } else {
      const coordinate = fixed[i];
      if (!Number.isSafeInteger(coordinate) || coordinate < 0 || coordinate >= shape[i]) {
        return { values: [], note: "轴 " + i + " 的固定索引需要介于 0 和 " + (shape[i] - 1) + " 之间。" };
      }
      start += BigInt(coordinate) * stride;
    }
    stride *= BigInt(shape[i]);
  }

  const limit = BigInt(values.length);
  if (start >= limit) {
    return { values: [], note: "此切片从扁平索引 " + start + " 开始，超出已返回的前 " + limit + " 个元素。可尝试更小的固定索引。" };
  }
  const line = [];
  for (let index = start; index < limit && line.length < shape[axis]; index += step) {
    line.push(values[Number(index)]);
  }
  const note = line.length < shape[axis]
    ? "轴 " + axis + " 共有 " + shape[axis] + " 项。当前返回全张量按 C 顺序排列的前 " + limit +
      " 个元素，此切片可显示轴索引 0 至 " + (line.length - 1) + "。"
    : "";
  return { values: line, note };
}

export function tensorSliceControls(record, present) {
  const shape = record.shape;
  const values = Array.isArray(record.values) ? record.values : [];
  const total = record.total ?? values.length;
  function flatten() {
    const note = total === 0 ? "空张量。" : (values.length < total
      ? "按 C 顺序显示前 " + values.length + " 个元素，共 " + total + " 个。" : "");
    present(values, "索引", note);
  }
  flatten();
  if (!Array.isArray(shape) || shape.length < 2 || !shape.every(n => Number.isSafeInteger(n) && n >= 0)) {
    return null;
  }
  const selectAxis = select([
    ["flat", "按 C 顺序展开"],
    ...shape.map((size, i) => [i, "沿轴 " + i + " · 长度 " + size])
  ], "flat", "张量视图");
  const fields = el("div", { class: "slice-coordinates" });
  const coordinates = Array(shape.length).fill(0);
  selectAxis.onchange = () => {
    fields.replaceChildren();
    if (selectAxis.value === "flat") {
      flatten();
      return;
    }
    const axis = Number(selectAxis.value);
    function render() {
      const line = slicePrefix(shape, values, axis, coordinates);
      present(line.values, "轴 " + axis + " 索引", line.note);
    }
    if (!shape.includes(0)) {
      shape.forEach((size, i) => {
        if (i === axis) return;
        const input = el("input", {
          type: "number", min: 0, max: size - 1, step: 1,
          value: Number.isFinite(coordinates[i]) ? coordinates[i] : ""
        });
        input.oninput = () => {
          coordinates[i] = input.valueAsNumber;
          render();
        };
        fields.append(field("固定轴 " + i + " 索引", input));
      });
    }
    render();
  };
  return el("div", { class: "stack" }, field("张量视图", selectAxis), fields);
}
