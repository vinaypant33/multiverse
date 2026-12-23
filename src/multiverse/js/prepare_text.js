// Focus a text field and select what will be replaced. Returns the text that
// the field should contain afterwards.
function (id, text, clear) {
  const mv = globalThis.multiverse;
  const element = mv.get(id);
  if (!element) return { status: "gone" };
  if (!mv.isEditable(element)) return { status: "not_editable" };
  if (mv.isSecret(element)) return { status: "secret" };
  if (element.readOnly) return { status: "read_only" };
  const before = mv.valueOf(element);
  element.focus();
  if (mv.activeElement() !== element && !element.contains(mv.activeElement())) {
    return { status: "no_focus" };
  }
  if (/^(date|time|month|week|datetime-local|color|range)$/.test(element.type)) {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
    setter.call(element, text);
    element.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
    element.dispatchEvent(new Event("change", { bubbles: true }));
    return { status: "done", expected: text };
  }
  if (element.isContentEditable) {
    const range = document.createRange();
    range.selectNodeContents(element);
    if (!clear) range.collapse(false);
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  } else if (clear) {
    element.select();
  } else {
    try {
      element.setSelectionRange(before.length, before.length);
    } catch {
      // Email and number fields do not support this; focus puts the caret last.
    }
  }
  return { status: "ready", expected: clear ? text : before + text, had_text: before !== "",
    limit: element.maxLength > 0 ? element.maxLength : null };
}
