import { button, caption, el, field, select } from "../../ui.js";
import { formJson, isObject, parseJson } from "../form-json.js";

const types = [["number", "数值"], ["boolean", "布尔值"], ["string", "字符串"],
  ["object", "对象"], ["array", "数组"], ["null", "空值"]];
const defaults = { number: 0, boolean: true, string: "", object: {}, array: [], null: null };

function typeOf(value) {
  if (value === null) return "null";
  return Array.isArray(value) ? "array" : typeof value;
}

function valueControl(type, value) {
  if (type === "null") return el("output", { class: "ce-null" }, "null");
  if (type === "boolean") return select([["true", "真（true）"], ["false", "假（false）"]], String(value), "参数值");
  if (type === "object" || type === "array") {
    return el("textarea", { rows: 2, spellcheck: "false", value: JSON.stringify(value, null, 2) });
  }
  return el("input", { type: "text", value: String(value), inputmode: type === "number" ? "decimal" : "text" });
}

function parameterRow(key, original, remove) {
  const name = el("input", { value: key, placeholder: "例如 num_classes", autocomplete: "off" });
  const kind = select(types, typeOf(original), "类型");
  const slot = el("div");
  let control;
  function replace(value) {
    control = valueControl(kind.value, value);
    slot.replaceChildren(field("参数值", control));
  }
  replace(original);
  kind.addEventListener("input", () => replace(defaults[kind.value]));
  const node = el("div", { class: "ce-param-row", role: "group", "aria-label": "构造参数行" },
    field("参数名", name), field("类型", kind), slot, button("删除参数", remove, "quiet ce-remove"));
  function entry(i) {
    const key = name.value;
    if (!key.trim()) throw new Error("第 " + (i + 1) + " 行需要参数名。");
    if (kind.value === "string") return [key, control.value];
    if (kind.value === "null") return [key, null];
    if (kind.value === "boolean") return [key, control.value === "true"];
    const value = parseJson(control.value.trim(), "参数 " + key);
    if (typeOf(value) !== kind.value) throw new Error("参数 " + key + " 的值与所选类型不一致。");
    return [key, value];
  }
  return { node, entry, focus: () => name.focus() };
}

function configObject(value) {
  if (!isObject(value)) throw new Error("构造参数需要是 JSON 对象。");
  if (Object.keys(value).some(key => !key.trim())) throw new Error("参数名不能为空。");
  return value;
}

export function parameterEditor(initialText, saveText) {
  const rows = [];
  const list = el("div", { class: "ce-list" });
  const empty = caption("当前使用 model.py 中的默认参数。");
  function update() {
    empty.hidden = rows.length > 0;
    list.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function add(key, value) {
    const item = parameterRow(key, value, () => {
      rows.splice(rows.indexOf(item), 1);
      item.node.remove();
      update();
    });
    rows.push(item);
    list.append(item.node);
    return item;
  }
  const plus = button("添加参数", () => {
    const item = add("", 0);
    update();
    item.focus();
  }, "quiet", "plus");
  const visual = el("div", { class: "ce-visual" }, empty, list, el("div", {}, plus));
  const editor = formJson({ name: "config", label: "构造参数", visual, initial: {}, saveText, validate: configObject,
    read() {
      const entries = rows.map((row, i) => row.entry(i));
      if (new Set(entries.map(([key]) => key)).size !== rows.length) throw new Error("参数名不能重复。");
      return Object.fromEntries(entries);
    },
    write(object) {
      rows.length = 0;
      list.replaceChildren();
      Object.entries(object).forEach(([key, value]) => add(key, value));
      empty.hidden = rows.length > 0;
    }
  });
  editor.loadText(initialText);
  return editor;
}
