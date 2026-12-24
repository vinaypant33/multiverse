function (id) {
  globalThis.webhand.startWatch(id ? globalThis.webhand.get(id) : null);
}
