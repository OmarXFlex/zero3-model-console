import {
  caption,
  el,
  select
} from "../ui.js";
import { tensorSliceControls } from "./tensor-slice.js";

const NS = "http://www.w3.org/2000/svg";

function svgNode(tag, attrs) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  return n;
}

function displayValue(value) {
  return Array.isArray(value) ? "[" + value.map(displayValue).join(", ") + "]" : value === null ?
    "非有限值" : String(value);
}

function pointsView(values, indexLabel, part = "原始值", integers = false) {
  const exactIntegers = integers && values.some(v => typeof v === "string" && /^-?\d+$/.test(v));
  const data = values.map(v => exactIntegers ? BigInt(v) : typeof v === "boolean" ? Number(v) : v);
  const drawable = v => typeof v === "bigint" || Number.isFinite(v);
  let low, high;
  for (const v of data)
    if (drawable(v)) {
      if (low === undefined || v < low) low = v;
      if (high === undefined || v > high) high = v;
    }
  if (low === undefined) return caption("此张量没有可绘制的有限数值。");
  const width = 640,
    height = 140,
    pad = 6;
  const x = i => pad + (width - 2 * pad) * (data.length === 1 ? .5 : i / (data.length - 1));
  const range = high - low;
  const fraction = v => exactIntegers ? Number((v - low) * 1000000n / range) / 1000000 : Number.isFinite(
    range) ? (v - low) / range : (v / 2 - low / 2) / (high / 2 - low / 2);
  const y = v => high === low ? height / 2 : height - pad - (height - 2 * pad) * fraction(v);
  const svg = svgNode("svg", {
    class: "plot",
    viewBox: "0 0 " + width + " " + height,
    preserveAspectRatio: "none",
    role: "img",
    "aria-label": "按元素索引绘制原始张量，数值范围 " + low + " 至 " + high
  });
  if (low < 0 && high > 0) {
    const zero = exactIntegers ? 0n : 0;
    svg.append(svgNode("line", {
      x1: pad,
      y1: y(zero),
      x2: width - pad,
      y2: y(zero),
      stroke: "currentColor",
      opacity: .22,
      "vector-effect": "non-scaling-stroke"
    }));
  }
  let path = "",
    resume = true;
  for (let i = 0; i < data.length; i++) {
    if (!drawable(data[i])) {
      resume = true;
      continue;
    }
    path += (resume ? "M" : "L") + x(i).toFixed(2) + " " + y(data[i]).toFixed(2) + " ";
    resume = false;
  }
  svg.append(svgNode("path", {
    d: path,
    fill: "none",
    stroke: "currentColor",
    "stroke-width": 2,
    "vector-effect": "non-scaling-stroke"
  }));
  if (data.length <= 32)
    for (let i = 0; i < data.length; i++)
      if (drawable(data[i])) svg.append(svgNode("circle", {
        cx: x(i),
        cy: y(data[i]),
        r: 3,
        fill: "currentColor"
      }));
  return el("figure", {
      class: "chart"
    }, el("figcaption", {
      class: "caption"
    }, part + " " + displayValue(low) + " 至 " + displayValue(high)), svg, el("div", {
      class: "axis"
    }, el("span", {}, indexLabel + " 0"), el("span", {}, String(values.length - 1))));
}
export function tensorPanel(title, records = []) {
  const heading = el("div", {class: "between tensor-heading"}, el("h2", {}, title));
  const area = el("section", {
    class: "panel stack"
  }, heading);
  if (!records.length) {
    area.append(caption("运行推理后显示命名张量及原始数值。"));
    return area;
  }
  const content = el("div", {
    class: "stack"
  });
  const pick = select(records.map((r, i) => [i, r.name]), 0, title + "张量");
  const metadata = el("code");

  function paint() {
    const r = records[Number(pick.value)] || records[0];
    const dims = Array.isArray(r.shape) ? "[" + r.shape.join(", ") + "]" : "—";
    const plots = el("div", { class: "stack" });
    const numbers = el("pre");
    const exact = el("details", {}, el("summary", {}, "查看原始数值"), numbers);
    const note = caption("");
    note.setAttribute("role", "status");
    const controls = tensorSliceControls(r, (values, indexLabel, description) => {
      note.textContent = description;
      note.hidden = !description;
      exact.hidden = values.length === 0;
      numbers.textContent = values.map(displayValue).join(", ");
      plots.replaceChildren();
      if (!values.length) return;
      if (r.dtype?.startsWith("complex")) {
        plots.append(pointsView(values.map(pair => pair[0]), indexLabel, "实部"),
          pointsView(values.map(pair => pair[1]), indexLabel, "虚部"));
      } else {
        plots.append(pointsView(values, indexLabel, "原始值", /^(u?int)/.test(r.dtype)));
      }
    });
    metadata.textContent = r.dtype + "  " + dims;
    content.replaceChildren();
    if (controls) content.append(controls);
    content.append(note, plots, exact);
  }
  pick.onchange = paint;
  heading.append(records.length > 1 ? pick : el("strong", {}, records[0].name), metadata);
  area.append(content);
  paint();
  return area;
}
