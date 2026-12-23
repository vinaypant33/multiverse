function (id, wanted) {
  const mv = globalThis.multiverse;
  const element = mv.get(id);
  if (!element) return { status: "gone" };
  if (element.tagName !== "SELECT") return { status: "not_dropdown" };
  if (mv.isDisabled(element)) return { status: "disabled" };
  const plain = (text) => mv.clean(text, 500).toLocaleLowerCase();
  const options = [...element.options];
  const option = options.find((item) => plain(item.label) === plain(wanted)) ||
    options.find((item) => item.value === wanted);
  if (!option) {
    return { status: "no_option", options: options.slice(0, 20).map((item) => mv.clean(item.label)) };
  }
  if (option.disabled || option.parentElement.disabled) return { status: "option_disabled" };
  element.focus();
  if (element.multiple) for (const item of options) item.selected = false;
  option.selected = true;
  element.dispatchEvent(new Event("input", { bubbles: true, composed: true }));
  element.dispatchEvent(new Event("change", { bubbles: true }));
  return { status: "ok", selected: mv.clean(option.label) };
}
