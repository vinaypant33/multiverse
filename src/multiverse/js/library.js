// Helpers shared by the other snippets. They live in an isolated world, so the
// web page can neither see nor change them.
function () {
  if (globalThis.multiverse) return;

  const ids = new WeakMap();
  const elements = new Map();
  const knownSecrets = new WeakSet();
  let nextId = 1;
  let watch = null;

  const ROLES = "button link checkbox radio tab menuitem menuitemcheckbox menuitemradio option " +
    "switch combobox textbox searchbox slider spinbutton treeitem";
  const SELECTOR = [
    "a[href]", "button", "input:not([type=hidden])", "select", "textarea", "summary", "label",
    "[contenteditable]", "[onclick]", "[tabindex]",
    ...ROLES.split(" ").map((role) => `[role=${role}]`),
  ].join(",");
  const SECRET_HINT = /passw|passcode|passphrase|one.?time|\botp\b|\bpin\b|\bcvv|\bcvc|card.?(number|no\b)|cc.?(num|csc)/i;
  const SEARCH_HINT = /search|query|find|खोज|khoj|^q$/i;
  const SKIPPED_TEXT = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEXTAREA", "SELECT", "TEMPLATE"]);

  const clean = (text, limit = 80) => {
    const short = (text || "").replace(/\s+/g, " ").trim();
    return short.length > limit ? short.slice(0, limit - 1) + "…" : short;
  };

  const idOf = (element) => {
    if (!ids.has(element)) {
      ids.set(element, nextId);
      elements.set(nextId, new WeakRef(element));
      nextId += 1;
    }
    return ids.get(element);
  };

  const get = (id) => {
    const element = elements.get(id)?.deref();
    return element?.isConnected ? element : null;
  };

  const isVisible = (element) => {
    if (!element.checkVisibility({ visibilityProperty: true })) return false;
    const box = element.getBoundingClientRect();
    return box.width > 0 && box.height > 0;
  };

  const isOnScreen = (element) => {
    const box = element.getBoundingClientRect();
    return box.bottom > 0 && box.right > 0 && box.top < innerHeight && box.left < innerWidth;
  };

  // Labels stand in for checkboxes and radios that a site has hidden.
  const controlOf = (element) => {
    if (element.tagName !== "LABEL") return element;
    return element.control || element;
  };

  const isEditable = (element) =>
    element.isContentEditable || element.tagName === "TEXTAREA" ||
    (element.tagName === "INPUT" &&
      !/^(button|submit|reset|image|checkbox|radio|file|hidden)$/.test(element.type));

  const isSecret = (element) => {
    if (!/^(INPUT|TEXTAREA)$/.test(element.tagName)) return false;
    const complete = element.getAttribute("autocomplete") || "";
    const secret = element.type === "password" || knownSecrets.has(element) ||
      /password|one-time-code|cc-/.test(complete) ||
      (isEditable(element) && SECRET_HINT.test(
        [element.name, element.id, element.placeholder, element.getAttribute("aria-label"),
          ...[...(element.labels || [])].map(labelText)].join(" ")));
    // Remember it, because "show password" buttons change the field type.
    if (secret) knownSecrets.add(element);
    return secret;
  };

  const roleOf = (element) => {
    const control = controlOf(element);
    const explicit = control.getAttribute("role");
    if (explicit) return explicit.split(" ")[0];
    const tag = control.tagName;
    if (tag === "A") return "link";
    if (tag === "SELECT") return "dropdown";
    if (tag === "INPUT") {
      if (/^(button|submit|reset|image)$/.test(control.type)) return "button";
      if (/^(checkbox|radio|file)$/.test(control.type)) return control.type;
      return "textbox";
    }
    if (isEditable(control)) return "textbox";
    return "button";
  };

  // Text of a label without the content of a field placed inside it.
  const labelText = (label) => {
    const walker = document.createTreeWalker(label, NodeFilter.SHOW_TEXT);
    const parts = [];
    while (walker.nextNode()) {
      if (!walker.currentNode.parentElement.closest("select, textarea, script, style")) {
        parts.push(walker.currentNode.data);
      }
    }
    return parts.join(" ");
  };

  const nameOf = (element) => {
    const control = controlOf(element);
    const labelled = (control.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
      .map((id) => control.getRootNode().getElementById?.(id)?.textContent).join(" ");
    const buttonValue = control.tagName === "INPUT" && /^(button|submit|reset)$/.test(control.type)
      ? control.value || (control.type === "button" ? "" : control.type) : "";
    const ownText = isEditable(control) || control.tagName === "SELECT"
      ? "" : control.innerText || control.querySelector?.("img[alt]")?.alt;
    return clean(
      labelled.trim() || control.getAttribute("aria-label") ||
      [...(control.labels || [])].map(labelText).join(" ").trim() ||
      buttonValue || ownText || control.placeholder || control.alt || control.title ||
      control.querySelector?.("svg title")?.textContent || control.name || "");
  };

  const isDisabled = (element) => {
    const control = controlOf(element);
    return control.matches(":disabled") || Boolean(control.closest("[aria-disabled=true]"));
  };

  const checkedOf = (element) => {
    const control = controlOf(element);
    if (/^(checkbox|radio)$/.test(control.type)) return control.checked;
    const aria = control.getAttribute("aria-checked");
    return aria === null ? null : aria === "true";
  };

  const valueOf = (element) => {
    if (element.tagName === "SELECT") {
      return [...element.selectedOptions].map((option) => clean(option.label)).join(", ");
    }
    return element.isContentEditable ? element.innerText : element.value;
  };

  const describe = (element) => {
    const control = controlOf(element);
    const info = { id: idOf(element), role: roleOf(element), name: nameOf(element) };
    if (isEditable(control)) {
      if (isSecret(control)) {
        info.private = true;
        if (control.value) info.value = "(hidden)";
      } else if (valueOf(control)) {
        info.value = clean(valueOf(control));
      }
    } else if (control.tagName === "SELECT") {
      info.value = valueOf(control);
      info.options = [...control.options].slice(0, 12).map((option) => clean(option.label, 40));
      if (control.options.length > 12) info.more_options = control.options.length - 12;
    }
    if (control.required) info.required = true;
    const checked = checkedOf(element);
    if (checked !== null) info.checked = checked;
    if (control.hasAttribute("aria-expanded")) {
      info.expanded = control.getAttribute("aria-expanded") === "true";
    }
    if (isDisabled(element)) info.disabled = true;
    return info;
  };

  const walk = function* (root) {
    for (const element of root.querySelectorAll("*")) {
      yield element;
      if (element.shadowRoot) yield* walk(element.shadowRoot);
    }
  };

  const isInteractive = (element) => {
    if (element.matches(SELECTOR)) {
      if (element.tagName === "LABEL") {
        const control = element.control;
        return Boolean(control) && /^(checkbox|radio|file)$/.test(control.type) &&
          !isVisible(control);
      }
      if (element.hasAttribute("contenteditable")) return element.isContentEditable;
      return !(element.getAttribute("tabindex") === "-1" &&
        !element.matches("a,button,input,select,textarea,summary,[role],[onclick]"));
    }
    // Plain elements that only look clickable: take the outermost one.
    if (getComputedStyle(element).cursor !== "pointer") return false;
    const parent = element.parentElement;
    return !(parent && getComputedStyle(parent).cursor === "pointer") &&
      !element.closest(SELECTOR) && !element.querySelector(SELECTOR);
  };

  const interactive = () =>
    [...walk(document)].filter((element) => isInteractive(element) && isVisible(element));

  const isCaptcha = (element) =>
    element.tagName === "IFRAME" &&
    /recaptcha\/(api2|enterprise)\/(anchor|bframe)|hcaptcha\.com|challenges\.cloudflare\.com/
      .test(element.src);

  const visibleText = (limit, onlyOnScreen) => {
    const parts = [];
    let length = 0;
    const visit = (node) => {
      if (length >= limit) return;
      if (node.nodeType === Node.TEXT_NODE) {
        const text = clean(node.data, limit);
        const parent = node.parentElement || node.getRootNode().host;
        if (!text || !parent || !isVisible(parent)) return;
        if (onlyOnScreen && !isOnScreen(parent)) return;
        parts.push(text);
        length += text.length + 1;
        return;
      }
      if (SKIPPED_TEXT.has(node.tagName)) return;
      for (const child of (node.shadowRoot || node).childNodes) visit(child);
    };
    if (document.body) visit(document.body);
    return parts.join(" ").slice(0, limit);
  };

  const elementAt = (x, y) => {
    let hit = document.elementFromPoint(x, y);
    while (hit?.shadowRoot) {
      const inner = hit.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === hit) break;
      hit = inner;
    }
    return hit;
  };

  const reaches = (target, hit) => {
    for (let node = hit; node; node = node.parentNode || node.host) {
      if (node === target) return true;
      if (node.tagName === "LABEL" && node.control === target) return true;
    }
    return false;
  };

  // True while the element, or something around it, plays an animation that ends.
  const isAnimating = (element) => {
    for (let node = element; node; node = node.parentNode || node.host) {
      if (node.getAnimations && node.nodeType === Node.ELEMENT_NODE &&
        node.getAnimations().some((animation) => animation.playState === "running" &&
          animation.effect?.getComputedTiming().endTime !== Infinity)) return true;
    }
    return false;
  };

  const activeElement = () => {
    let active = document.activeElement;
    while (active?.shadowRoot?.activeElement) active = active.shadowRoot.activeElement;
    return active;
  };

  const formDetails = (control) => {
    const form = control.form || control.closest("form");
    if (!form) return null;
    const fields = [...form.elements].filter((field) =>
      (isEditable(field) || /^(SELECT)$/.test(field.tagName) || /^(checkbox|radio|file)$/.test(field.type)) &&
      field.type !== "hidden");
    const hints = (field) =>
      [field.name, field.id, field.placeholder, field.getAttribute("aria-label")];
    const isChoice = (field) => /^(checkbox|radio)$/.test(field.type);
    const isFilled = (field) => isChoice(field) ? field.checked : Boolean(valueOf(field));
    const risky = fields.some((field) =>
      isSecret(field) || /^(email|tel|file)$/.test(field.type) || field.tagName === "TEXTAREA");
    const search = Boolean(form.closest("[role=search], search")) ||
      fields.some((field) => field.type === "search" ||
        hints(field).some((hint) => hint && SEARCH_HINT.test(hint)));
    return {
      search: search && !risky && form.method === "get",
      fields: fields.filter((field) => !isSecret(field) && isFilled(field)).slice(0, 20)
        .map((field) => ({
          name: nameOf(field), value: isChoice(field) ? "selected" : clean(valueOf(field), 200),
        })),
    };
  };

  const inspect = (element) => {
    const control = controlOf(element);
    const href = control.tagName === "A" ? control.getAttribute("href") || "" : null;
    return {
      ...describe(element),
      editable: isEditable(control),
      secret: isSecret(control),
      type: control.type || "",
      submits: /^(submit|image)$/.test(control.type || "") && Boolean(control.form),
      navigates: href !== null && !/^(#|javascript:|$)/i.test(href),
      search: control.type === "search" || Boolean(control.closest("[role=search], search")) ||
        [control.name, control.id, control.placeholder, control.getAttribute("aria-label")]
          .some((hint) => hint && SEARCH_HINT.test(hint)),
      in_dialog: Boolean(control.closest("dialog, [role=dialog], [role=alertdialog]")),
      form: formDetails(control),
    };
  };

  const startWatch = (element) => {
    stopWatch();
    const state = { received: false, changed: false };
    const onEvent = (event) => {
      if (event.isTrusted && (!element || event.type === "keydown" ||
        event.composedPath().some((node) => reaches(element, node)))) state.received = true;
    };
    const observer = new MutationObserver(() => { state.changed = true; });
    const options = { subtree: true, childList: true, attributes: true, characterData: true };
    observer.observe(document, options);
    const root = element?.getRootNode();
    if (root && root !== document) observer.observe(root, options);
    for (const type of ["click", "keydown"]) addEventListener(type, onEvent, true);
    watch = {
      state,
      stop: () => {
        observer.disconnect();
        for (const type of ["click", "keydown"]) removeEventListener(type, onEvent, true);
      },
    };
  };

  const stopWatch = () => {
    watch?.stop();
    watch = null;
  };

  globalThis.multiverse = {
    activeElement, checkedOf, clean, controlOf, describe, elementAt, get, idOf, inspect,
    interactive, isAnimating, isCaptcha, isInteractive, isDisabled, isEditable, isOnScreen, isSecret, isVisible, nameOf, reaches, roleOf,
    startWatch, stopWatch, valueOf, visibleText, walk,
    watchState: () => watch?.state ?? null,
  };
}
