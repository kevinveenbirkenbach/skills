const FullText = (() => {
  "use strict";
  const DELAY = 600;
  const PRESS = 500;
  const GRACE = 200;
  const COPIED = 1000;
  const GAP = 8;
  const TRAIL = 150;
  const STILL = 4;
  const CANDIDATE = "[data-full], [data-tip], [title], [data-full-title]";
  const CODE = "code, pre, kbd, samp, .mono, [data-full-kind=\"code\"]";
  const ELLIPSIS = "…";
  const CLIPS = new Set(["hidden", "clip"]);
  const SVG = "http://www.w3.org/2000/svg";
  const ICON = "⧉";
  const DONE = "✓";
  const SPOKEN = "Ctrl+C copies";
  const FLIP = {above: "below", below: "above", left: "right", right: "left"};
  const view = {tip: null, body: null, icon: null, doc: null, anchor: null, pending: null, quiet: null, stashed: null, keyed: false, tap: false, text: "", motion: null, timer: 0, hide: 0, press: 0, flip: 0, trail: []};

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
   * unshortened control, which hintOf() shows instead.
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
   * @param node - an element of the page.
   * @returns its hint (requirement 264): data-tip, else the native title, else the title shown() moved aside; null
   * without one. Every former native title tooltip shows through the hub's tooltip.
   */
  const hintOf = (node) => node.getAttribute("data-tip") || node.getAttribute("title") || node.getAttribute("data-full-title") || null;

  /**
   * @param target - the element an event reached.
   * @returns {node, text} of the nearest element at or above it with a full text or a hint, else null.
   */
  function find(target) {
    for (let node = target && target.closest ? target.closest(CANDIDATE) : null; node; node = node.parentElement ? node.parentElement.closest(CANDIDATE) : null) {
      const text = fullOf(node) || hintOf(node);
      if (text) {
        return {node, text};
      }
    }
    return null;
  }

  /**
   * @param trail - pointer samples {x, y, t}, t in milliseconds.
   * @param now - the moment the motion is asked for.
   * @returns {dx, dy, x, y}: the pointer's motion over the last TRAIL ms and where it ended; null for a pointer that
   * moved less than STILL pixels or brought fewer than two samples.
   */
  function heading(trail, now) {
    const recent = trail.filter((sample) => now - sample.t <= TRAIL);
    if (recent.length < 2) {
      return null;
    }
    const last = recent[recent.length - 1];
    const dx = last.x - recent[0].x;
    const dy = last.y - recent[0].y;
    return Math.max(Math.abs(dx), Math.abs(dy)) < STILL ? null : {dx, dy, x: last.x, y: last.y};
  }

  /**
   * @param motion - heading() of the pointer's last movement, null for none.
   * @param anchor - {left, top, right, bottom} of the element.
   * @param room - {width, height} of the window.
   * @returns {v, h}: the quadrant opposite the pointer's last movement, "above" for a pointer that moved down and
   * "left" for one that moved right. An axis the pointer moved less than STILL pixels along takes the half with more
   * room beside the element; a keyboard focus or a still pointer opens below on the right.
   */
  function quadrantOf(motion, anchor, room) {
    if (!motion) {
      return {v: "below", h: "right"};
    }
    const away = (delta, before, after, [back, ahead]) => {
      if (Math.abs(delta) < STILL) {
        return before > after ? back : ahead;
      }
      return delta > 0 ? back : ahead;
    };
    return {v: away(motion.dy, anchor.top, room.height - anchor.bottom, ["above", "below"]), h: away(motion.dx, anchor.left, room.width - anchor.right, ["left", "right"])};
  }

  /**
   * @param anchor - {left, top, right, bottom} of the element.
   * @param size - {width, height} of the tooltip.
   * @param room - {width, height} of the window, measured when the tooltip opens.
   * @param motion - heading() of the pointer's last movement; null or left out for a keyboard focus or a still pointer.
   * @returns {left, top, side}: the tooltip in the quadrant quadrantOf() picks (side "above-left" and so on), off the
   * element vertically and running from the pointer, else beside the element on the quadrant's horizontal side, else
   * beside it on the other side, else in the quadrant's vertical mirror; without room anywhere pinned inside the window
   * (side "pinned"). Every spot stays GAP inside the window and only "pinned" may cover the element.
   */
  function place(anchor, size, room, motion) {
    const across = (left) => Math.min(Math.max(GAP, left), Math.max(GAP, room.width - GAP - size.width));
    const along = (top) => Math.min(Math.max(GAP, top), Math.max(GAP, room.height - GAP - size.height));
    const {v, h} = quadrantOf(motion, anchor, room);
    const pointed = motion && Number.isFinite(motion.x);
    const x = pointed ? Math.min(Math.max(motion.x, anchor.left), anchor.right) : (h === "left" ? anchor.right : anchor.left);
    const tops = {above: anchor.top - GAP - size.height, below: anchor.bottom + GAP};
    const lefts = {left: anchor.left - GAP - size.width, right: anchor.right + GAP};
    const fits = {above: tops.above >= GAP, below: tops.below + size.height <= room.height - GAP, left: lefts.left >= GAP, right: lefts.right + size.width <= room.width - GAP};
    const corner = (vertical) => ({side: `${vertical}-${h}`, fits: fits[vertical], left: across(h === "left" ? x - size.width : x), top: tops[vertical]});
    const beside = (horizontal) => ({side: horizontal, fits: fits[horizontal], left: lefts[horizontal], top: along(v === "above" ? anchor.bottom - size.height : anchor.top)});
    const spot = [corner(v), beside(h), beside(FLIP[h]), corner(FLIP[v])].find((one) => one.fits) || {side: "pinned", left: corner(v).left, top: along(tops[v])};
    return {left: Math.round(spot.left), top: Math.round(spot.top), side: spot.side};
  }

  /**
   * @param node - an element of the page.
   * @param text - its hint.
   * Gives the node a hub tooltip instead of a native title (requirement 264), and an aria-label when it shows no text
   * and has none, so a screen reader still names it.
   */
  function tip(node, text) {
    node.setAttribute("data-tip", text);
    node.removeAttribute("title");
    node.removeAttribute("data-full-title");
    if (!node.hasAttribute("aria-label") && !String(node.textContent || "").trim()) {
      node.setAttribute("aria-label", text);
    }
  }

  function stash(node) {
    if (node.hasAttribute("title")) {
      node.setAttribute("data-full-title", node.getAttribute("title"));
      node.removeAttribute("title");
    }
    if (!node.hasAttribute("aria-label") && !String(node.textContent || "").trim()) {
      node.setAttribute("aria-label", hintOf(node));
    }
  }

  function track(event) {
    if (event.pointerType === "touch" || !Number.isFinite(event.clientX) || !Number.isFinite(event.clientY)) {
      return;
    }
    const now = Date.now();
    view.trail = [...view.trail.filter((sample) => now - sample.t <= TRAIL), {x: event.clientX, y: event.clientY, t: now}];
    view.motion = heading(view.trail, now) || view.motion;
  }

  function build(document) {
    const tip = document.createElement("div");
    tip.id = "fulltext";
    tip.className = "fulltext";
    tip.setAttribute("role", "tooltip");
    tip.hidden = true;
    const body = document.createElement("div");
    body.className = "fulltext-body";
    const icon = document.createElement("span");
    icon.className = "fulltext-copy";
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = ICON;
    const spoken = document.createElement("span");
    spoken.className = "fulltext-key";
    spoken.textContent = SPOKEN;
    tip.append(body, icon, spoken);
    document.body.append(tip);
    Object.assign(view, {tip, body, icon, doc: document});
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
   * @param motion - heading() of the pointer's last movement; null or left out for a focus, a long press or a still
   * pointer, which open the tooltip below on the right.
   * @param tap - true for a long press: the tooltip then takes taps, and a tap on it copies its text.
   * Shows the whole text beside the node, wrapped, monospace inside code, on the spot place() picks once, and moves
   * the node's title aside so the browser's own tooltip does not show over it; hide() puts it back. A text taller
   * than the window is cut with a fade and "…" (class fulltext-cut); Ctrl+C still copies all of it.
   */
  function show(found, motion, tap) {
    if (!view.tip) {
      return;
    }
    window.clearTimeout(view.timer);
    window.clearTimeout(view.hide);
    window.clearTimeout(view.flip);
    view.pending = null;
    if (view.anchor !== found.node) {
      release(view.anchor);
    }
    view.anchor = found.node;
    view.text = found.text;
    stash(found.node);
    found.node.setAttribute("aria-describedby", "fulltext");
    view.body.textContent = found.text;
    view.body.classList.toggle("fulltext-code", Boolean(found.node.closest(CODE)));
    view.icon.textContent = ICON;
    view.tap = Boolean(tap);
    view.tip.classList.toggle("fulltext-touch", view.tap);
    view.tip.style.left = "0px";
    view.tip.style.top = "0px";
    view.tip.hidden = false;
    view.tip.classList.toggle("fulltext-cut", view.body.scrollHeight > view.body.clientHeight + 1);
    const spot = place(found.node.getBoundingClientRect(), view.tip.getBoundingClientRect(), {width: window.innerWidth, height: window.innerHeight}, motion);
    view.tip.style.left = `${spot.left}px`;
    view.tip.style.top = `${spot.top}px`;
    view.tip.setAttribute("data-side", spot.side);
  }

  function hide() {
    window.clearTimeout(view.timer);
    view.pending = null;
    if (!view.tip || view.tip.hidden) {
      return;
    }
    view.tip.hidden = true;
    view.tap = false;
    release(view.anchor);
    view.anchor = null;
  }

  const open = () => Boolean(view.tip && !view.tip.hidden);

  function unstash() {
    if (view.stashed && view.stashed !== view.anchor) {
      release(view.stashed);
    }
    view.stashed = null;
  }

  /**
   * @param found - {node, text} of find().
   * Opens the tooltip once the pointer has rested DELAY ms, in the quadrant away from its last movement.
   */
  function arm(found) {
    window.clearTimeout(view.timer);
    view.pending = found;
    view.timer = window.setTimeout(() => show(found, view.motion), DELAY);
  }

  function move(event) {
    track(event);
    if (view.pending && event.pointerType !== "touch") {
      arm(view.pending);
    }
  }

  /**
   * @param event - a pointerover.
   * Takes the native title off the element at once, so the browser never shows its own tooltip, and waits for the
   * pointer to rest; an open tooltip stays where it is while the pointer moves inside its element.
   */
  function over(event) {
    track(event);
    if (event.pointerType === "touch") {
      return;
    }
    const found = find(event.target);
    window.clearTimeout(view.timer);
    view.pending = null;
    if (!found) {
      if (open()) {
        later(hide, GRACE);
      }
      return;
    }
    if (found.node !== view.stashed) {
      unstash();
      stash(found.node);
      view.stashed = found.node;
    }
    if (found.node === view.anchor && open()) {
      window.clearTimeout(view.hide);
      return;
    }
    arm(found);
  }

  function out(event) {
    const to = event.relatedTarget;
    if (view.anchor && !view.tap && (!to || !view.anchor.contains(to))) {
      later(hide, GRACE);
    }
    if (!to || !event.target.contains(to)) {
      window.clearTimeout(view.timer);
      view.pending = null;
    }
    if (view.stashed && (!to || !view.stashed.contains(to))) {
      unstash();
    }
  }

  function press(event) {
    view.keyed = false;
    if (event.pointerType !== "touch" || (view.tap && view.tip.contains(event.target))) {
      return;
    }
    const found = find(event.target);
    window.clearTimeout(view.press);
    hide();
    if (found) {
      view.press = window.setTimeout(() => show(found, null, true), PRESS);
    }
  }

  function tapped(event) {
    if (view.tap && open() && view.tip.contains(event.target)) {
      copy();
    }
  }

  /**
   * @returns whether the user holds a text selection, in the page or inside a field, which Ctrl+C then copies instead.
   */
  function selecting() {
    const field = view.doc.activeElement;
    if (field && typeof field.selectionStart === "number" && field.selectionStart !== field.selectionEnd) {
      return true;
    }
    return String(view.doc.getSelection() || "") !== "";
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(view.text);
    } catch {
      return;
    }
    window.clearTimeout(view.flip);
    view.icon.textContent = DONE;
    view.flip = window.setTimeout(() => {
      view.icon.textContent = ICON;
    }, COPIED);
  }

  function key(event) {
    view.keyed = true;
    if (event.key === "Escape" && open()) {
      const anchor = view.anchor;
      hide();
      view.quiet = anchor;
      if (anchor && anchor.focus) {
        anchor.focus({preventScroll: true});
      }
      return;
    }
    const chord = (event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && String(event.key).toLowerCase() === "c";
    if (chord && open() && !selecting()) {
      event.preventDefault();
      copy();
    }
  }

  /**
   * @param document - the page's document.
   * Builds the one tooltip of the hub and listens on the whole page: 600 ms of pointer rest opens it on a shortened
   * text or a hint, a focus on a shortened text, a keyboard focus on a hint too, a long press on touch. It never takes
   * the mouse: clicks and hovers pass through it. While it shows, Ctrl+C (Cmd+C) copies its whole text unless the
   * user holds a selection, and its corner icon turns ✓ for COPIED ms; screen readers hear "Ctrl+C copies" in its
   * description. A long press opens it tappable: a tap on it copies, a tap elsewhere closes it. Esc closes it and hands the focus back to the
   * anchor, whose focus then opens nothing until it leaves. Esc still reaches the page, like a native title tooltip:
   * the menu or popup under the tooltip closes on the same key.
   */
  function boot(document) {
    build(document);
    document.addEventListener("pointermove", move, {passive: true});
    document.addEventListener("pointerover", over);
    document.addEventListener("pointerout", out);
    document.addEventListener("pointerdown", press);
    document.addEventListener("click", tapped);
    document.addEventListener("pointerup", () => window.clearTimeout(view.press));
    document.addEventListener("pointercancel", () => window.clearTimeout(view.press));
    document.addEventListener("focusin", (event) => {
      const found = find(event.target);
      if (found && found.node !== view.quiet && !(view.tap && open() && found.node === view.anchor) && (view.keyed || fullOf(found.node))) {
        show(found);
      }
    });
    document.addEventListener("focusout", (event) => {
      if (view.quiet && view.quiet.contains(event.target)) {
        view.quiet = null;
      }
      if (!view.tap) {
        later(hide, GRACE);
      }
    });
    document.addEventListener("keydown", key, true);
    window.addEventListener("scroll", hide, {capture: true, passive: true});
  }

  return {DELAY, PRESS, GAP, TRAIL, COPIED, ICON, DONE, SPOKEN, shortened, fullOf, hintOf, find, heading, quadrantOf, place, tip, show, hide, open, boot};
})();
if (typeof module === "object" && module.exports) {
  module.exports = FullText;
}
