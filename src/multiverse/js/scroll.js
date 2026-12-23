// Scroll the page, or the scrollable area around an element.
function (id, direction, screens) {
  const mv = globalThis.multiverse;
  const page = document.scrollingElement || document.documentElement;
  const canScroll = (element) =>
    element.scrollHeight > element.clientHeight + 1 &&
    (element === page || /auto|scroll|overlay/.test(getComputedStyle(element).overflowY));
  let area = page;
  if (id) {
    const element = mv.get(id);
    if (!element) return { status: "gone" };
    area = element;
    while (area && !canScroll(area)) area = area.parentElement || area.getRootNode().host;
    area ||= page;
  } else if (!canScroll(page)) {
    const size = (element) => element.clientWidth * element.clientHeight;
    area = [...mv.walk(document)]
      .filter((element) => canScroll(element) && mv.isVisible(element) && mv.isOnScreen(element))
      .sort((a, b) => size(b) - size(a))[0] || page;
  }
  const height = area === page ? innerHeight : area.clientHeight;
  const before = area.scrollTop;
  const step = height * 0.85 * screens;
  const top = { up: before - step, down: before + step, top: 0, bottom: area.scrollHeight }[direction];
  area.scrollTo({ top, behavior: "instant" });
  const after = area.scrollTop;
  return {
    status: "ok",
    moved: Math.round(after - before),
    at_top: after <= 1,
    at_bottom: after + height >= area.scrollHeight - 2,
  };
}
