function () {
  return {
    ready: document.readyState === "complete",
    width: innerWidth,
    status: performance.getEntriesByType("navigation")[0]?.responseStatus || null,
  };
}
