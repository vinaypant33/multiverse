// List interactive elements, those on screen first in page order.
function (wholePage, textLimit) {
  const mv = globalThis.multiverse;
  const all = mv.interactive();
  const listed = wholePage ? all : all.filter(mv.isOnScreen);
  const captcha = [...mv.walk(document)].some((element) => {
    if (element.tagName !== "IFRAME" || !mv.isVisible(element)) return false;
    const box = element.getBoundingClientRect();
    return box.width >= 200 && box.height >= 50 &&
      /recaptcha\/(api2|enterprise)\/(anchor|bframe)|hcaptcha\.com|challenges\.cloudflare\.com/.test(element.src);
  });
  return {
    title: mv.clean(document.title),
    elements: listed.map(mv.describe),
    above: all.filter((element) => element.getBoundingClientRect().bottom <= 0).length,
    below: all.filter((element) => element.getBoundingClientRect().top >= innerHeight).length,
    text: textLimit ? mv.visibleText(textLimit, !wholePage) : "",
    login: all.some((element) => element.type === "password"),
    captcha,
  };
}
