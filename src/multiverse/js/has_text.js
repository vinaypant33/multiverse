function (text) {
  const plain = (value) => value.replace(/\s+/g, " ").toLocaleLowerCase();
  return plain(globalThis.multiverse.visibleText(2000000, false)).includes(plain(text));
}
