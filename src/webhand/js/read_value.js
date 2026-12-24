function (id) {
  const mv = globalThis.webhand;
  const element = mv.get(id);
  return element && !mv.isSecret(element) ? { value: mv.valueOf(element) } : null;
}
