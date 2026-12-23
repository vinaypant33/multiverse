function (id) {
  const element = globalThis.multiverse.get(id);
  if (!element) return null;
  const box = element.getBoundingClientRect();
  return { x: box.left, y: box.top, width: box.width, height: box.height };
}
