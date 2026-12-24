function () {
  const mv = globalThis.webhand;
  const active = document.hasFocus() ? mv.activeElement() : null;
  if (!active || active.tagName === "IFRAME") return null;
  return active === document.body || active === document.documentElement
    ? { id: 0 } : mv.inspect(active);
}
