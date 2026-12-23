function () {
  return {
    ready: document.readyState === "complete",
    width: innerWidth,
    height: innerHeight,
    scale: devicePixelRatio,
    status: performance.getEntriesByType("navigation")[0]?.responseStatus || null,
  };
}
