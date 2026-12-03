export async function request(path, {
  method = "GET",
  data,
  headers,
  signal
} = {}) {
  const init = {
    method,
    signal,
    credentials: "same-origin",
    headers: {
      Accept: "application/json", ...headers
    }
  };
  if (data instanceof FormData) init.body = data;
  else if (data !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(data);
  }
  const response = await fetch(path, init);
  let body = null;
  if (response.status !== 204) {
    if ((response.headers.get("Content-Type") || "").includes("json")) body = await response.json();
    else body = await response.text();
  }
  if (!response.ok) throw new Error(body?.error || body?.detail || (typeof body === "string" && !body
    .startsWith("<") && body.slice(0, 450)) || "请求失败（HTTP " + response.status + "）");
  return body;
}
export function segment(id) {
  return encodeURIComponent(String(id));
}
export function sameId(a, b) {
  return a != null && b != null && String(a) === String(b);
}
export const terminal = status => ["succeeded", "failed", "cancelled"].includes(status);
export const jobStatus = status => ({
  queued: "排队中",
  running: "执行中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消"
} [status] || status || "未知");
export function delay(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("页面已切换", "AbortError"));
      return;
    }
    const cancel = () => {
      clearTimeout(timer);
      reject(new DOMException("页面已切换", "AbortError"));
    };
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", cancel);
      resolve();
    }, ms);
    signal.addEventListener("abort", cancel, {
      once: true
    });
  });
}
export function localURL(value) {
  if (!value) return "";
  try {
    const url = new URL(value, location.origin);
    return url.origin === location.origin && /^https?:$/.test(url.protocol) ? url.href : "";
  } catch {
    return "";
  }
}
