// The element that will receive key presses in this frame, if any.
function () {
  const mv = globalThis.multiverse;
  const active = document.hasFocus() ? mv.activeElement() : null;
  if (!active || active.tagName === "IFRAME") return null;
  return active === document.body || active === document.documentElement
    ? { id: 0 } : mv.inspect(active);
}
