function (id) {
  const element = globalThis.webhand.get(id);
  return element && globalThis.webhand.inspect(element);
}
