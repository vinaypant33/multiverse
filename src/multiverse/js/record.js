// Tells the recorder what the user does. Private fields are never reported.
function () {
  const m = globalThis.multiverse;
  if (m.recording || typeof globalThis.multiverseRecord !== "function") return;
  m.recording = true;
  const send = (kind, element, more = {}) => {
    if (m.isSecret(element)) return globalThis.multiverseRecord('{"kind":"private"}');
    globalThis.multiverseRecord(JSON.stringify({
      kind, role: m.roleOf(element), name: m.nameOf(element), ...more,
    }));
  };
  const typed = new WeakMap(); // the value that has been reported last
  let changing = null;
  let lastClick = [null, 0];

  const target = (event) => event.composedPath()[0];
  const report = (field) => {
    changing = null;
    const value = m.valueOf(field);
    if (typed.get(field) === value) return;
    typed.set(field, value);
    send("type", field, { text: m.isSecret(field) ? "" : value });
  };

  addEventListener("input", (event) => {
    const field = target(event);
    if (event.isTrusted && m.isEditable(field) && changing !== field) {
      changing = field;
      send("begin", field);
    }
  }, true);
  addEventListener("change", (event) => {
    const field = target(event);
    if (!event.isTrusted) return;
    if (field.tagName === "SELECT") {
      send("select", field, { text: field.selectedOptions[0]?.label ?? "" });
    } else if (m.isEditable(field)) report(field);
  }, true);
  addEventListener("keydown", (event) => {
    const field = target(event);
    if (event.isTrusted && event.key === "Enter" && field.tagName === "INPUT" && m.isEditable(field)) {
      report(field);
      send("enter", field);
    }
  }, true);
  addEventListener("click", (event) => {
    if (!event.isTrusted) return;
    let element = target(event);
    while (element && !(element.nodeType === 1 && m.isInteractive(element))) {
      element = element.parentNode || element.host;
    }
    if (!element) return;
    element = m.controlOf(element);
    if (m.isEditable(element) || /^(SELECT|OPTION|LABEL)$/.test(element.tagName)) return;
    // A click on a label is followed by a second one on its field. Enter in a
    // form also clicks its button, but that click has no position.
    const now = performance.now();
    if (lastClick[0] === element && now - lastClick[1] < 60) return;
    lastClick = [element, now];
    if (event.detail === 0 && m.isEditable(m.activeElement() ?? element)) return;
    if (changing) report(changing);
    send("click", element);
  }, true);
}
