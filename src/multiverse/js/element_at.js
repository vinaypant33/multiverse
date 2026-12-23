// What is at a point of this frame: a nested frame, or the control around it.
function (x, y) {
  const mv = globalThis.multiverse;
  const hit = mv.elementAt(x, y);
  if (!hit) return null;
  if (hit.tagName === "IFRAME") {
    const box = hit.getBoundingClientRect();
    const style = getComputedStyle(hit);
    return {
      captcha: mv.isCaptcha(hit),
      frame: {
        x: box.left + hit.clientLeft + parseFloat(style.paddingLeft),
        y: box.top + hit.clientTop + parseFloat(style.paddingTop),
      },
    };
  }
  for (let node = hit; node; node = node.parentNode || node.host) {
    if (node.nodeType === Node.ELEMENT_NODE && mv.isInteractive(node)) {
      return { captcha: false, control: mv.inspect(node) };
    }
  }
  return { captcha: false };
}
