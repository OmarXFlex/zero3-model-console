import {
  localURL
} from "./api.js";

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (["value", "checked", "disabled", "required", "hidden", "readonly"].includes(key)) node[
      key === "readonly" ? "readOnly" : key] = value;
    else node.setAttribute(key, String(value));
  }
  node.append(...children.flat(Infinity).filter(x => x !== null && x !== undefined && x !== false));
  return node;
}
const paths = {
  home: "M3 10 12 3l9 7 M5 9v12h5v-7h4v7h5V9",
  monitor: "M3 3v18h18 M6 15l5-5 4 4 5-7",
  dataset: "M3 6a9 3 0 1 0 18 0a9 3 0 0 0-18 0 M3 6v12a9 3 0 0 0 18 0V6 M3 12a9 3 0 0 0 18 0",
  settings: "M12 9a3 3 0 1 0 0 6a3 3 0 0 0 0-6 M10 2h4l.7 3.1 2 .9 2.8-1.5 2.8 2.8-1.5 2.8.9 2L24 14v-4 M22 14l-3.1.7-.9 2 1.5 2.8-2.8 2.8-2.8-1.5-2 .9L14 24 M10 22l-.7-3.1-2-.9-2.8 1.5-2.8-2.8 1.5-2.8-.9-2L0 10 M2 10l3.1-.7.9-2L4.5 4.5 7.3 1.7 10 3",
  upload: "M7 17H5a4 4 0 0 1-.5-8 7 7 0 0 1 13-2 5 5 0 0 1 1 10h-2 M12 21V11 M8 15l4-4 4 4",
  network: "M12 3a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5 M4.5 17a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5 M19.5 17a2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5 M10.8 7.7l-5 9.5 M13.2 7.7l5 9.5 M7 19.5h10",
  rocket: "M13 15 9 11c1-4 6-8 12-8 0 6-4 11-8 12z M9 11H5l-3 5 6-1 M13 15v4l-5 3 1-6 M6 19l-3 3 M15 7a2 2 0 1 0 4 0a2 2 0 1 0-4 0",
  target: "M12 4a8 8 0 1 0 0 16a8 8 0 0 0 0-16 M12 9a3 3 0 1 0 0 6a3 3 0 0 0 0-6 M12 1v6 M12 17v6 M1 12h6 M17 12h6",
  arrow: "M3 12h18m-7-7 7 7-7 7",
  check: "M12 2a10 10 0 1 0 0 20a10 10 0 0 0 0-20 M7 12l3 3 7-7",
  storage: "M5 3h14l3 12v6H2v-6z M2 15h20 M6 18h2",
  clock: "M12 2a10 10 0 1 0 0 20a10 10 0 0 0 0-20 M12 6v6l4 2",
  models: "M3 7 12 2l9 5-9 5z M3 12l9 5 9-5 M3 17l9 5 9-5",
  deployments: "M4 4h7v7H4z M14 4h6v5h-6z M4 14h7v6H4z M14 12h6v8h-6z",
  debug: "M3 17l5-8 4 5 5-10 4 5",
  conversion: "M3 7h16l-3-3 M21 17H5l3 3",
  logs: "M6 3h9l4 4v14H6z M9 10h7 M9 14h7 M9 18h4",
  device: "M5 6h14v12H5z M8 2v4 M12 2v4 M16 2v4 M8 18v4 M12 18v4 M16 18v4 M2 9h3 M2 14h3 M19 9h3 M19 14h3",
  plus: "M12 5v14 M5 12h14",
  trash: "M3 6h18 M8 6V3h8v3 M6 6l1 15h10l1-15 M10 10v7 M14 10v7",
  x: "M6 6l12 12 M18 6 6 18",
  download: "M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5",
  file: "M5 3h9l5 5v13H5z M14 3v6h5",
  start: "M7 4l13 8-13 8z",
  stop: "M5 5h14v14H5z",
  refresh: "M3 10a9 9 0 0 1 16-4l2 3 M21 3v6h-6 M21 14a9 9 0 0 1-16 4l-2-3 M3 21v-6h6"
};
export function icon(key, size = 21) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [k, v] of Object.entries({
      width: size,
      height: size,
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      "stroke-width": 1.7,
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      "aria-hidden": "true"
    })) svg.setAttribute(k, String(v));
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", paths[key] || paths.file);
  svg.append(path);
  return svg;
}
export const row = (...items) => el("div", {
  class: "row"
}, items);
export const stack = (...items) => el("div", {
  class: "stack"
}, items);
export const panel = (...items) => el("section", {
  class: "panel stack"
}, items);
export const caption = text => el("p", {
  class: "caption"
}, text);
export const button = (label, click, cls = "", glyph = null) => el("button", {
  type: "button",
  class: cls,
  onclick: click
}, glyph && icon(glyph), label);
export const field = (label, control, help = "") => el("label", {
  class: "field"
}, el("span", {}, label), control, help && el("span", {
  class: "caption"
}, help));
export const head = (title, detail, actions = null) => el("header", {
  class: "page-head"
}, el("div", {}, el("h1", {}, title), detail && el("p", {}, detail)), actions);
export function select(items, value, label) {
  const node = el("select", {
    "aria-label": label
  }, items.map(([k, text]) => el("option", {
    value: k
  }, text)));
  if (value != null) node.value = String(value);
  return node;
}
export function empty(title, detail, action = null, key = "models") {
  return el("div", {
    class: "empty"
  }, el("span", {
    class: "empty-mark"
  }, icon(key, 27)), el("h2", {}, title), detail && caption(detail), action);
}
export function badge(text, tone = "") {
  return el("span", {
    class: ("chip " + tone).trim()
  }, text);
}
export function identity(m, compact = false) {
  const wrap = el("span", {
    class: "identity" + (compact ? " compact" : ""),
    "aria-hidden": "true"
  });
  const chars = Array.from(m.name || "模");
  let hash = 0;
  for (const c of chars) hash = (hash * 31 + c.codePointAt(0)) >>> 0;
  wrap.style.background = "hsl(" + hash % 360 + " 39% 36%)";
  const initials = chars[0] + (chars.length > 1 ? chars.at(-1) : "");
  wrap.textContent = initials;
  const src = localURL(m.icon_url);
  if (src) {
    const img = el("img", {
      src,
      alt: ""
    });
    img.addEventListener("error", () => {
      wrap.textContent = initials;
    }, {
      once: true
    });
    wrap.replaceChildren(img);
  }
  return wrap;
}
export function modelTitle(m, compact = false, sub = "") {
  return el("div", {
    class: "id-row"
  }, identity(m, compact), el("div", {}, el(compact ? "h3" : "h2", {}, m.name), caption(sub || m
    .version)));
}
export const backendLabel = k => ({
  cpu: "CPU · ONNX Runtime",
  npu: "NPU · RKNN Runtime"
} [k] || k);
export function backends(initial, allowed, change = () => {}, reasons = {}) {
  const radios = new Map();
  const group = "backend-" + ++sequence;
  const choices = ["cpu", "npu"].map(key => {
    const enabled = allowed.includes(key);
    const radio = el("input", {
      type: "radio",
      name: group,
      value: key,
      disabled: !enabled,
      checked: key === initial
    });
    radio.addEventListener("change", () => {
      if (radio.checked) change(key);
    });
    radios.set(key, radio);
    const detail = enabled ? (key === "cpu" ? "ONNX Runtime" : "RKNN Runtime") : (reasons[key] || (
      key === "cpu" ? "缺少 ONNX" : "缺少 RKNN"));
    return el("label", {
      class: "backend"
    }, radio, el("span", {}, el("strong", {}, key.toUpperCase()), el("small", {}, detail)));
  });
  return {
    node: el("fieldset", {}, el("legend", {}, "推理后端"), el("div", {
      class: "choices"
    }, choices)),
    value: () => [...radios.entries()].find(([, r]) => r.checked)?.[0]
  };
}
let sequence = 0,
  activeDialog = null,
  toastTimer = 0;
export function toast(text) {
  const host = document.getElementById("notifications");
  host.replaceChildren(el("div", {
    class: "toast"
  }, text));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => host.replaceChildren(), 4200);
}
export function closeDialogs() {
  activeDialog?.close();
}
export function modal(title, {
  wide = false
} = {}) {
  closeDialogs();
  const dialog = el("dialog", {
    class: wide ? "wide" : ""
  });
  const titleId = "dialog-title-" + ++sequence;
  const body = el("div", {
    class: "modal-body stack"
  });
  const err = el("p", {
    class: "error",
    role: "alert"
  });
  const close = () => dialog.close();
  const x = button("", close, "icon-action", "x");
  x.setAttribute("aria-label", "关闭");
  dialog.setAttribute("aria-labelledby", titleId);
  dialog.append(el("div", {
    class: "modal-head"
  }, el("h2", {
    id: titleId
  }, title), x), body);
  const fin = [];
  dialog.addEventListener("close", () => {
    fin.forEach(fn => fn());
    dialog.remove();
    if (activeDialog === dialog) activeDialog = null;
  }, {
    once: true
  });
  document.body.append(dialog);
  activeDialog = dialog;
  dialog.showModal();
  return {
    dialog,
    body,
    error: err,
    close,
    dispose: fn => fin.push(fn)
  };
}
export function submitForm(form, submit, err, work) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    err.textContent = "";
    try {
      await work();
    } catch (e) {
      if (e.name !== "AbortError") err.textContent = e.message;
    } finally {
      submit.disabled = false;
    }
  });
}
export function confirmAction(title, description, label, perform) {
  const d = modal(title);
  const submit = el("button", {
    type: "submit",
    class: "danger-fill"
  }, label);
  const form = el("form", {
    class: "stack"
  }, el("p", {}, description), d.error, el("div", {
    class: "modal-foot"
  }, button("取消", d.close), submit));
  d.body.append(form);
  submitForm(form, submit, d.error, async () => {
    await perform();
    d.close();
  });
}
export function assetLink(path, label, primary = false) {
  const href = localURL(path);
  return href ? el("a", {
    class: "action" + (primary ? " primary" : ""),
    href,
    download: ""
  }, icon("download"), label) : null;
}
export function dateText(value) {
  if (!value) return "—";
  let raw = value;
  if (typeof raw === "number" && raw < 1e12) raw *= 1000;
  const d = new Date(raw);
  return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString("zh-CN", {
    hour12: false
  });
}
