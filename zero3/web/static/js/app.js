import {
  request
} from "./api.js";
import {
  button,
  closeDialogs,
  el,
  empty,
  icon
} from "./ui.js";
import {
  library
} from "./pages/models.js";
import {
  deployments
} from "./pages/deployments.js";
import {
  debug
} from "./pages/debug.js";
import {
  conversion
} from "./pages/conversion.js";
import {
  logs
} from "./pages/logs.js";
import {
  device
} from "./pages/device.js";

import { home, monitor } from "./pages/home.js";

const routes = {
  home: ["首页", home],
  models: ["模型管理", library],
  conversion: ["模型转换", conversion],
  deployments: ["部署运行", deployments],
  debug: ["推理测试", debug],
  dataset: ["数据集测试", debug],
  monitor: ["推理监控", monitor],
  device: ["系统设置", device],
  logs: ["运行日志", logs]
};
const nav = document.getElementById("navigation"),
  main = document.getElementById("workspace");
for (const [key, [name]] of Object.entries(routes)) nav.append(el("a", {
  href: "#/" + key,
  "data-route": key
}, icon(key), name));
let controller;

function currentRoute() {
  const [raw, query = ""] = location.hash.replace(/^#\/?/, "").split("?");
  return {
    key: Object.hasOwn(routes, raw) ? raw : "home",
    params: new URLSearchParams(query)
  };
}

function go(key, params = {}) {
  const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !==
    null && v !== "")).toString();
  const hash = "#/" + key + (query ? "?" + query : "");
  if (location.hash === hash) render();
  else location.hash = hash;
}
async function render() {
  controller?.abort();
  closeDialogs();
  controller = new AbortController();
  const {
    signal
  } = controller;
  const {
    key,
    params
  } = currentRoute();
  for (const a of nav.children) {
    if (a.dataset.route === key) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.title = routes[key][0] + " · 模型部署台";
  main.dataset.page = key;
  main.replaceChildren(el("div", {
    class: "loading",
    role: "status"
  }, "正在读取" + routes[key][0] + "…"));
  let writes = 0;
  const ctx = {
    params,
    key,
    signal,
    go,
    refresh: render,
    get: path => request(path, {
      signal
    }),
    writing: () => writes > 0,
    write: async (path, method, data, headers) => {
      writes++;
      try {
        return await request(path, {
          method,
          data,
          headers,
          signal
        });
      } finally {
        writes--;
      }
    }
  };
  try {
    const result = await routes[key][1](ctx);
    if (!signal.aborted) {
      result.classList.add("page-view");
      main.replaceChildren(result);
      main.scrollTop = 0;
    }
  } catch (e) {
    if (!signal.aborted) main.replaceChildren(empty("页面数据读取失败", e.message, button("重新加载", render,
      "primary", "refresh"), key));
  }
  if (!signal.aborted) void updateDevice(signal);
}
async function updateDevice(signal) {
  const link = document.getElementById("device-link");
  let result = null;
  try {
    result = await request("/api/device", {
      signal
    });
  } catch {
    if (signal.aborted) return;
  }
  if (signal.aborted) return;
  link.replaceChildren(el("span", {
    class: "light-dot" + (result?.online ? " online" : "")
  }), el("span", {}, (result?.name || "设备") + " · " + (result?.online ? "在线" : "未连接")));
}
window.addEventListener("hashchange", render);
void render();
