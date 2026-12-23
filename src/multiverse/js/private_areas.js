// Where passwords, card numbers and similar fields are, so they can be masked.
function () {
  const mv = globalThis.multiverse;
  return [...mv.walk(document)]
    .filter((element) => mv.isSecret(element) && mv.isVisible(element))
    .map((element) => {
      const box = element.getBoundingClientRect();
      return { x: box.left, y: box.top, width: box.width, height: box.height };
    });
}
