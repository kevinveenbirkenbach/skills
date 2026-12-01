const FullText = (() => {
  "use strict";
  const DELAY = 300;
  const PRESS = 500;
  const GRACE = 200;
  const GAP = 8;
  const CANDIDATE = "[data-full], [title], [data-full-title]";
  const CODE = "code, pre, kbd, samp, .mono, [data-full-kind=\"code\"]";
  const ELLIPSIS = "…";
  const CLIPS = new Set(["hidden", "clip"]);
  const SVG = "http://www.w3.org/2000/svg";
  const view = {tip: null, body: null, copy: null, anchor: null, quiet: null, text: "", timer: 0, hide: 0, press: 0};

  /**
   * @param node - an element of the page.
   * @returns whether the text on screen is shortened: an overflow cut by CSS ellipsis or line clamp, or a text the code
   * cut and ended with "…". Only an overflow the element clips counts: a visible one shows all of its text, and an
   * icon's SVG clips by default without hiding any.
   */
  function shortened(node) {
    const shown = String(node.textContent || "").trim();
    const cut = (one) => {
      if (one.namespaceURI === SVG) {
        return false;
      }
      const look = getComputedStyle(one);
      return (CLIPS.has(look.overflowX) && one.scrollWidth > one.clientWidth + 1) || (CLIPS.has(look.overflowY) && one.scrollHeight > one.clientHeight + 1);
    };
    return shown.endsWith(ELLIPSIS) || cut(node) || [...(node.children || [])].some(cut);
  }

  /**
   * @param node - an element carrying data-full, or a title that the code set from the data.
   * @returns the full text to show: data-full as the code set it while the text on screen differs from it or is
   * shortened, else the element's title while its text on screen is shortened; null for a plain hint on an
   * unshortened control, which keeps its native title.
   */
  function fullOf(node) {
    if (node.hasAttribute("data-full")) {
      const full = node.getAttribute("data-full");
      return full && (shortened(node) || full !== String(node.textContent || "").trim()) ? full : null;
    }
    const title = node.getAttribute("data-full-title") || node.getAttribute("title");
    return title && shortened(node) ? title : null;
  }

  /**
   * @param target - the element an event reached.
   * @returns {node, text} of the nearest element at or above it with a full text, else null.
   */
  function find(target) {
    for (let node = target && target.closest ? target.closest(CANDIDATE) : null; node; node = node.parentElement ? node.parentElement.closest(CANDIDATE) : null) {
      const text = fullOf(node);
      if (text) {
        return {node, text};
      }
    }
    return null;
  }

  /**
   * @param anchor - {left, top, right, bottom} of the shortened element.
   * @param size - {width, height} of the tooltip.
   * @param room - {width, height} of the window.
   * @returns {left, top} that keep the tooltip inside the window: below the anchor, above it when only there it fits,
   * else pinned to the window's edge, its left edge under the anchor's and moved in from the right.
   */
  function place(anchor, size, room) {
    const below = anchor.bottom + GAP;
    const above = anchor.top - GAP - size.height;
    const top = below + size.height <= room.height - GAP ? below : above >= GAP ? above : Math.max(GAP, room.height - GAP - size.height);
    const left = Math.min(Math.max(GAP, anchor.left), Math.max(GAP, room.width - GAP - size.width));
    return {left: Math.round(left), top: Math.round(top)};
  }

  function build(document) {
    const tip = document.createElement("div");
    tip.id = "fulltext";
    tip.className = "fulltext";
    tip.setAttribute("role", "tooltip");
    tip.hidden = true;
    const body = document.createElement("div");
    body.className = "fulltext-body";
    const copy = document.createElement("button");
    copy.type = "button";
    copy.className = "btn small ghost fulltext-copy";
    copy.textContent = "Copy";
    copy.setAttribute("aria-label", "Copy the whole text");
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(view.text);
        copy.textContent = "Copied";
      } catch (error) {
        copy.textContent = "Copy failed";
      }
    });
    tip.append(body, copy);
    tip.addEventListener("pointerenter", () => window.clearTimeout(view.hide));
    tip.addEventListener("pointerleave", () => later(hide, GRACE));
    document.body.append(tip);
    Object.assign(view, {tip, body, copy});
  }

  function later(run, ms) {
    window.clearTimeout(view.hide);
    view.hide = window.setTimeout(run, ms);
  }

  function release(node) {
    if (node && node.hasAttribute("data-full-title")) {
      node.setAttribute("title", node.getAttribute("data-full-title"));
      node.removeAttribute("data-full-title");
    }
    if (node) {
      node.removeAttribute("aria-describedby");
    }
  }

  /**
   * @param found - {node, text} of find().
   * Shows the whole text beside the node, wrapped, monospace inside code, and moves the node's title aside so the
   * browser's own tooltip does not show over it; hide() puts it back.
   */
  function show(found) {
    if (!view.tip) {
      return;
    }
    window.clearTimeout(view.timer);
    window.clearTimeout(view.hide);
    if (view.anchor !== found.node) {
      release(view.anchor);
    }
    view.anchor = found.node;
    view.text = found.text;
    if (found.node.hasAttribute("title")) {
      found.node.setAttribute("data-full-title", found.node.getAttribute("title"));
      found.node.removeAttribute("title");
    }
    found.node.setAttribute("aria-describedby", "fulltext");
    view.body.textContent = found.text;
    view.body.classList.toggle("fulltext-code", Boolean(found.node.closest(CODE)));
    view.copy.textContent = "Copy";
    view.tip.style.left = "0px";
    view.tip.style.top = "0px";
    view.tip.hidden = false;
    const spot = place(found.node.getBoundingClientRect(), view.tip.getBoundingClientRect(), {width: window.innerWidth, height: window.innerHeight});
    view.tip.style.left = `${spot.left}px`;
    view.tip.style.top = `${spot.top}px`;
  }

  function hide() {
    window.clearTimeout(view.timer);
    if (!view.tip || view.tip.hidden) {
      return;
    }
    view.tip.hidden = true;
    release(view.anchor);
    view.anchor = null;
  }

  const open = () => Boolean(view.tip && !view.tip.hidden);

  function over(event) {
    if (event.pointerType === "touch" || (view.tip && view.tip.contains(event.target))) {
      return;
    }
    const found = find(event.target);
    window.clearTimeout(view.timer);
    if (!found) {
      if (open()) {
        later(hide, GRACE);
      }
      return;
    }
    if (found.node === view.anchor && open()) {
      window.clearTimeout(view.hide);
      return;
    }
    view.timer = window.setTimeout(() => show(found), DELAY);
  }

  function out(event) {
    const to = event.relatedTarget;
    if (view.anchor && (!to || (!view.anchor.contains(to) && !view.tip.contains(to)))) {
      later(hide, GRACE);
    }
    if (!to || !event.target.contains(to)) {
      window.clearTimeout(view.timer);
    }
  }

  function press(event) {
    if (event.pointerType !== "touch") {
      return;
    }
    const found = find(event.target);
    window.clearTimeout(view.press);
    if (found) {
      view.press = window.setTimeout(() => show(found), PRESS);
    } else if (open() && !view.tip.contains(event.target)) {
      hide();
    }
  }

  function key(event) {
    if (event.key === "Escape" && open()) {
      const anchor = view.anchor;
      hide();
      view.quiet = anchor;
      if (anchor && anchor.focus) {
        anchor.focus({preventScroll: true});
      }
    }
  }

  /**
   * @param document - the page's document.
   * Builds the one tooltip of the hub and listens on the whole page: 300 ms of hover or a focus opens it on a
   * shortened text, it stays while the pointer is over it, Esc closes it, a long press opens it on touch. Esc hands the
   * focus back to the anchor, whose focus then opens nothing until it leaves. Esc still reaches the page, like a native
   * title tooltip: the menu or popup under the tooltip closes on the same key.
   */
  function boot(document) {
    build(document);
    document.addEventListener("pointerover", over);
    document.addEventListener("pointerout", out);
    document.addEventListener("pointerdown", press);
    document.addEventListener("pointerup", () => window.clearTimeout(view.press));
    document.addEventListener("pointercancel", () => window.clearTimeout(view.press));
    document.addEventListener("focusin", (event) => {
      const found = view.tip.contains(event.target) ? null : find(event.target);
      if (found && found.node !== view.quiet) {
        show(found);
      }
    });
    document.addEventListener("focusout", (event) => {
      if (view.quiet && view.quiet.contains(event.target)) {
        view.quiet = null;
      }
      if (!event.relatedTarget || !view.tip.contains(event.relatedTarget)) {
        later(hide, GRACE);
      }
    });
    document.addEventListener("keydown", key, true);
    window.addEventListener("scroll", (event) => {
      if (!view.tip.contains(event.target)) {
        hide();
      }
    }, {capture: true, passive: true});
  }

  return {DELAY, PRESS, GAP, shortened, fullOf, find, place, show, hide, open, boot};
})();
if (typeof module === "object" && module.exports) {
  module.exports = FullText;
}
