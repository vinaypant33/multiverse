// Scroll an element into view and find a point where a click really reaches it.
// The role and name must still be those the caller saw and the user approved.
function (id, role, name, scroll) {
  const mv = globalThis.multiverse;
  const element = mv.get(id);
  if (!element) return { status: "gone" };
  if (mv.roleOf(element) !== role || mv.nameOf(element) !== name) return { status: "changed" };
  if (!mv.isVisible(element)) return { status: "hidden" };
  if (mv.isDisabled(element)) return { status: "disabled" };
  if (scroll) element.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
  let blocker = null;
  for (const box of element.getClientRects()) {
    for (const [across, down] of [[0.5, 0.5], [0.25, 0.5], [0.75, 0.5], [0.5, 0.25], [0.5, 0.75]]) {
      const x = box.left + box.width * across;
      const y = box.top + box.height * down;
      const hit = mv.elementAt(x, y);
      if (hit && mv.reaches(element, hit)) {
        return { status: "ok", x, y, animating: mv.isAnimating(element) };
      }
      blocker ||= hit;
    }
  }
  return { status: "covered", by: blocker ? mv.nameOf(blocker) : "" };
}
