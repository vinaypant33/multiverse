function (id) {
  globalThis.multiverse.startWatch(id ? globalThis.multiverse.get(id) : null);
}
