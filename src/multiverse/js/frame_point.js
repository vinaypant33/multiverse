// Runs on an <iframe> element: convert a point inside it to the parent frame.
function (x, y) {
  const mv = globalThis.multiverse;
  const box = this.getBoundingClientRect();
  const style = getComputedStyle(this);
  const parentX = box.left + this.clientLeft + parseFloat(style.paddingLeft) + x;
  const parentY = box.top + this.clientTop + parseFloat(style.paddingTop) + y;
  return {
    x: parentX,
    y: parentY,
    visible: mv.isVisible(this),
    on_screen: mv.isOnScreen(this),
    reachable: mv.elementAt(parentX, parentY) === this,
  };
}
