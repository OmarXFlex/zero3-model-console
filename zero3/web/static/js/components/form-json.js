import { button, el, field } from "../ui.js";

export function isObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

export function parseJson(text, label) {
  try {
    return JSON.parse(text, (_, value) => {
      if (typeof value === "number" && (!Number.isFinite(value) ||
        (Number.isInteger(value) && !Number.isSafeInteger(value)))) {
        throw new RangeError("数值超出浏览器可精确编辑的范围。");
      }
      return value;
    });
  } catch (error) {
    if (error instanceof RangeError) throw error;
    throw new Error(label + "的 JSON 格式有误。");
  }
}

// The visible editor owns the submitted value. Invalid text stays editable,
// and opening the alternate view never discards an unfinished form row.
export function formJson({ name, label, visual, read, write, validate, initial,
  changed = () => {}, saveText = () => {} }) {
  const source = el("textarea", { name, rows: 8, spellcheck: "false", class: "ce-source" });
  const sourceField = field(label + " JSON", source);
  const status = el("p", { class: "ce-error", role: "status", hidden: true });
  const mode = button("高级 JSON", toggle, "quiet ce-mode");
  const restore = button("放弃无效 JSON 并返回表单", () => {
    saveText(lastGood);
    source.value = lastGood;
    showForm();
  }, "quiet");
  restore.hidden = true;
  sourceField.hidden = true;
  const node = el("div", { class: "ce-editor" }, visual, sourceField,
    el("div", { class: "ce-modebar" }, mode, restore), status);
  let lastGood = JSON.stringify(initial, null, 2);
  let inJson = false;
  let typed = false;
  let incomplete = false;

  function message(text) {
    status.textContent = text;
    status.hidden = !text;
  }

  function showForm() {
    inJson = false;
    visual.hidden = false;
    sourceField.hidden = true;
    mode.textContent = "高级 JSON";
    restore.hidden = true;
    message("");
  }

  function captureRows() {
    const value = read();
    lastGood = JSON.stringify(value, null, 2);
    source.value = lastGood;
    return value;
  }

  function captureSource() {
    const value = validate(parseJson(source.value, label));
    lastGood = JSON.stringify(value, null, 2);
    return value;
  }

  function toggle() {
    if (inJson) {
      if (typed) {
        try { captureSource(); }
        catch (error) { message(error.message); source.focus(); return; }
      }
      showForm();
      return;
    }
    incomplete = false;
    typed = false;
    message("");
    try { captureRows(); }
    catch {
      incomplete = true;
      source.value = lastGood;
      message("表单中有未完成的项目。可直接编辑下方的 JSON，或返回表单继续填写。");
    }
    inJson = true;
    visual.hidden = true;
    sourceField.hidden = false;
    mode.textContent = "返回表单";
    source.focus();
  }

  visual.addEventListener("input", () => {
    changed();
    try {
      captureRows();
      saveText(lastGood);
      message("");
    } catch (error) {
      message(error.message);
    }
  });

  source.addEventListener("input", () => {
    changed();
    typed = true;
    saveText(source.value);
    try {
      write(captureSource());
      incomplete = false;
      restore.hidden = true;
      message("");
    } catch (error) {
      restore.hidden = false;
      message(error.message);
    }
  });

  function reset(value) {
    write(value);
    lastGood = JSON.stringify(value, null, 2);
    source.value = lastGood;
    typed = false;
    incomplete = false;
    showForm();
  }

  function loadText(text) {
    try {
      reset(validate(parseJson(text, label)));
    } catch {
      toggle();
      source.value = text;
      source.dispatchEvent(new Event("input"));
    }
  }

  function value() {
    try {
      const result = inJson && (typed || !incomplete) ? captureSource() : captureRows();
      message("");
      return result;
    } catch (error) {
      message(error.message);
      if (inJson) source.focus();
      throw error;
    }
  }

  reset(initial);
  return { node, reset, loadText, value };
}
