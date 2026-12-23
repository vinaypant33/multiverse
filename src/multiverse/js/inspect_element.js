function (id) {
  const element = globalThis.multiverse.get(id);
  return element && globalThis.multiverse.inspect(element);
}
