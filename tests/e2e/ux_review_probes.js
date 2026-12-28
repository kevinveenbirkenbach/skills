/**
 * @param {{text: number, large: number, ring: number, target: number}} least contrast of small text, of large text and of a
 * focus ring or control outline, and the edge of a pointer target in px.
 * @returns {Object<string, function(): Promise<*>>} one probe per name.
 */
const uxReview = (least) => {
  const paint = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
  paint.canvas.width = paint.canvas.height = 1;
  const parsed = new Map();
  const rgba = (value) => {
    if (!parsed.has(value)) {
      paint.clearRect(0, 0, 1, 1);
      paint.fillStyle = "rgba(0, 0, 0, 0)";
      paint.fillStyle = value;
      paint.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = paint.getImageData(0, 0, 1, 1).data;
      parsed.set(value, [r, g, b, a / 255]);
    }
    return parsed.get(value);
  };
  const over = (top, under) => {
    const alpha = top[3] + under[3] * (1 - top[3]);
    return alpha === 0 ? [0, 0, 0, 0] : [...[0, 1, 2].map((at) => (top[at] * top[3] + under[at] * under[3] * (1 - top[3])) / alpha), alpha];
  };
  const light = (colour) => {
    const [r, g, b] = colour.slice(0, 3).map((value) => (value / 255 <= 0.04045 ? value / 255 / 12.92 : ((value / 255 + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const ratio = (one, other) => {
    const [high, low] = [light(one), light(other)].sort((a, b) => b - a);
    return (high + 0.05) / (low + 0.05);
  };
  const skies = () => Ambience.SKY.flatMap(([, top, bottom]) => [rgba(top), rgba(bottom)]);
  /**
   * @param {Element} node the element that is looked at.
   * @returns {number[]} what it is painted on: its own and its ancestors' fills, composited; alpha below 1 lets the sky through.
   */
  const backdrop = (node) => {
    const layers = [];
    for (let up = node; up && up !== document.documentElement; up = up.parentElement) {
      const colour = rgba(getComputedStyle(up).backgroundColor);
      if (colour[3] > 0) {
        layers.push(colour);
      }
      if (colour[3] >= 0.999) {
        break;
      }
    }
    return layers.reverse().reduce((under, layer) => over(layer, under), [0, 0, 0, 0]);
  };
  const faded = (node) => {
    let total = 1;
    for (let up = node; up && up !== document.documentElement; up = up.parentElement) {
      total *= Number(getComputedStyle(up).opacity);
    }
    return total;
  };
  /**
   * @param {number[]} ink the colour that is read.
   * @param {number[]} behind what backdrop() found.
   * @returns {number[]} the lowest and the highest contrast over every sky the page can draw.
   */
  const range = (ink, behind) => {
    const found = (behind[3] >= 0.999 ? [behind] : skies().map((sky) => over(behind, sky))).map((ground) => ratio(over(ink, ground), ground));
    return [Math.min(...found), Math.max(...found)];
  };
  const seen = (node) => node.getClientRects().length > 0 && node.checkVisibility({visibilityProperty: true, opacityProperty: true}) && !node.closest('.sprite, [aria-hidden="true"], #tip, #fulltext, #toasts');
  const off = (node) => Boolean(node.closest(':disabled, [aria-disabled="true"]'));
  const tagOf = (node) => node.tagName.toLowerCase() + (node.id ? `#${node.id}` : "") + [...node.classList].slice(0, 3).map((one) => `.${one}`).join("");
  const pathOf = (node) => {
    const parts = [];
    for (let up = node; up && up !== document.body && parts.length < 3; up = up.parentElement) {
      parts.unshift(tagOf(up));
    }
    return parts.join(" > ");
  };
  const worded = (root) => {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const found = new Set();
    while (walker.nextNode()) {
      const holder = walker.currentNode.parentElement;
      if (walker.currentNode.textContent.trim() && holder && seen(holder) && !off(holder)) {
        found.add(holder);
      }
    }
    return [...found];
  };
  const inkOf = (node) => {
    const style = getComputedStyle(node);
    const colour = rgba(node instanceof SVGElement ? style.fill : style.color);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    return {ink: [...colour.slice(0, 3), colour[3] * faded(node)], need: large ? least.large : least.text};
  };
  const unreadable = (holder) => worded(holder).filter((node) => node === holder || !rgba(getComputedStyle(node).backgroundColor)[3]).map((node) => {
    const {ink, need} = inkOf(node);
    const [low] = range(ink, backdrop(node));
    return low < need ? `${pathOf(node)} "${text(node).slice(0, 24)}" ${low.toFixed(2)}` : null;
  }).filter(Boolean);
  /**
   * @param {CSSStyleDeclaration} style a computed style.
   * @returns {{spread: number, blur: number, away: number, tone: number[]}[]} its outer shadows.
   */
  const shadows = (style) => (style.boxShadow === "none" ? [] : style.boxShadow.split(/,(?![^(]*\))/)).filter((part) => !part.includes("inset")).map((part) => {
    const [tone] = part.match(/[a-z]+\([^)]*\)/);
    const [x, y, blur, spread] = part.replace(tone, "").match(/-?[\d.]+px/g).map(parseFloat);
    return {spread, blur, away: Math.hypot(x, y), tone: rgba(tone)};
  });
  const solidBand = (style) => shadows(style).some((one) => one.spread > 0 && one.tone[3] >= 0.5);
  const moving = () => document.getAnimations().some((one) => one.playState === "running" && Number.isFinite(one.effect.getComputedTiming().endTime));
  const drawn = () => `${document.querySelectorAll("*").length} ${document.getElementById("main").textContent.length} ${document.documentElement.scrollHeight}`;
  /**
   * @returns {Promise<boolean>} whether the screen came up, and two looks in a row then found the same page with nothing that ends still moving.
   */
  const ready = async () => {
    const shown = await screenShown(8000);
    let last = null;
    const still = await until(() => {
      const now = moving() || document.readyState !== "complete" ? null : drawn();
      const same = now !== null && now === last;
      last = now;
      return same;
    }, 8000);
    return shown && Boolean(still);
  };
  const inView = ({box}) => box.width > 0 && box.height > 0 && box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth;
  const boxed = (node) => ({node, box: node.getBoundingClientRect()});

  const sky = async () => {
    const shown = await ready();
    const main = document.getElementById("main");
    const bare = (node) => {
      for (let up = node; up && up !== main; up = up.parentElement) {
        if (rgba(getComputedStyle(up).backgroundColor)[3] > 0 && up.getBoundingClientRect().width < main.clientWidth / 2) {
          return false;
        }
      }
      return true;
    };
    const texts = worded(main).filter((node) => !node.closest('.legend-chip[aria-pressed="false"]'));
    const weak = texts.map((node) => {
      const {ink, need} = inkOf(node);
      const [low, high] = range(ink, backdrop(node));
      return low < need && (high >= need || bare(node)) ? `${pathOf(node)} "${text(node).slice(0, 24)}" ${low.toFixed(2)}` : null;
    }).filter(Boolean);
    return {shown, measured: texts.length, weak};
  };

  const filled = async () => {
    const shown = await ready();
    const holders = all("button, summary, a, .badge, .banner .text").filter((node) => seen(node) && !off(node) && text(node))
      .filter((node) => rgba(getComputedStyle(node.matches(".banner .text") ? node.closest(".banner") : node).backgroundColor)[3] >= 0.999);
    return {shown, measured: holders.length, weak: holders.flatMap(unreadable)};
  };

  const held = async () => {
    const shown = await ready();
    const key = all(".composer-foot .ptt").find(seen);
    key.dataset.ptt = "held";
    await until(() => !moving(), 4000);
    return {shown, measured: worded(key).length, weak: unreadable(key)};
  };

  const spot = async () => {
    await ready();
    const box = all(".banner .btn").filter(seen)[0].getBoundingClientRect();
    return [Math.round(box.left + box.width / 2), Math.round(box.top + box.height / 2)];
  };

  const hovered = async () => {
    await ready();
    const under = all(".banner .btn").filter((node) => node.matches(":hover"));
    return {hovered: under.length, weak: under.flatMap(unreadable)};
  };

  /**
   * @returns {Promise<{shown: boolean, measured: number, inside: number, weak: string[]}>} the targets WCAG 2.5.8 finds too small:
   * below the least edge, and a circle of that size on their centre touches another target or another small target's circle. A
   * link in a sentence and a native checkbox or radio do not count.
   */
  const targets = async () => {
    const shown = await ready();
    const boxes = all('a[href], button, summary, select, input:not([type="hidden"]), textarea, [role="button"], [role="tab"], [tabindex]:not([tabindex="-1"])').filter((node) => seen(node) && !off(node))
      .filter((node) => !(node.matches("a") && getComputedStyle(node).display === "inline" && node.parentElement.textContent.trim() !== text(node)))
      .filter((node) => !(node.matches('input[type="checkbox"], input[type="radio"]') && getComputedStyle(node).appearance !== "none"))
      .map(boxed).filter(inView);
    const small = ({box}) => box.width < least.target - 0.5 || box.height < least.target - 0.5;
    const centre = ({box}) => [box.left + box.width / 2, box.top + box.height / 2];
    const reach = (one, other) => {
      const [x, y] = centre(one);
      if (small(other)) {
        const [ox, oy] = centre(other);
        return Math.hypot(x - ox, y - oy) < least.target;
      }
      const dx = Math.max(other.box.left - x, 0, x - other.box.right);
      const dy = Math.max(other.box.top - y, 0, y - other.box.bottom);
      return Math.hypot(dx, dy) < least.target / 2;
    };
    const weak = boxes.filter(small).filter((one) => boxes.some((other) => other !== one && !one.node.contains(other.node) && !other.node.contains(one.node) && reach(one, other)))
      .map(({node, box}) => `${pathOf(node)} "${name(node).slice(0, 24)}" ${Math.round(box.width)}x${Math.round(box.height)}`);
    return {shown, measured: boxes.length, inside: boxes.filter(({node}) => node.closest("#main")).length, weak};
  };

  /**
   * @param {Element} node the focused control.
   * @returns {{host: Element, style: CSSStyleDeclaration}|undefined} the box that draws its ring: the control, a face inside it or its frame.
   */
  const ringOf = (node) => [node, ...all("*", node), ...[node.parentElement, node.parentElement && node.parentElement.parentElement].filter(Boolean)]
    .map((host) => ({host, style: getComputedStyle(host)}))
    .find(({style}) => style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 1.5 && rgba(style.outlineColor)[3] > 0.5);
  const cutters = (host, reach) => {
    const box = host.getBoundingClientRect();
    const found = [];
    for (let up = host.parentElement; up && up !== document.documentElement; up = up.parentElement) {
      const flow = getComputedStyle(up);
      const clip = up.getBoundingClientRect();
      const beyond = (by) => [
        flow.overflowX !== "visible" && box.left - by < clip.left - 0.5,
        flow.overflowY !== "visible" && box.top - by < clip.top - 0.5,
        flow.overflowX !== "visible" && box.right + by > clip.right + 0.5,
        flow.overflowY !== "visible" && box.bottom + by > clip.bottom + 0.5,
      ].some(Boolean);
      if (!beyond(0) && beyond(reach)) {
        found.push(tagOf(up));
      }
    }
    return found;
  };
  /**
   * @param {{host: Element, style: CSSStyleDeclaration}} drawnBy what ringOf() found.
   * @param {number} reach how far the ring stands out of its box in px; 0 or less for one inside it.
   * @returns {number} the lowest contrast of the ring against what it lies on: its own box, a solid band around it or the page behind it.
   */
  const ringContrast = ({host, style}, reach) => {
    const colour = rgba(style.outlineColor);
    if (reach <= 0) {
      return range(colour, backdrop(host))[0];
    }
    const halo = shadows(style).find((one) => one.blur === 0 && one.away === 0 && one.spread >= reach + 1 && one.tone[3] >= 0.999);
    return halo ? ratio(colour, halo.tone) : range(colour, backdrop(host.parentElement))[0];
  };
  const innerFaults = (style) => [
    parseFloat(style.borderTopWidth) > 0 && ratio(rgba(style.outlineColor), rgba(style.borderTopColor)) < 1.2 ? "lost on its own border" : "",
    solidBand(style) ? "band over its neighbours" : "",
  ];
  const ringFault = (node) => {
    const drawnBy = ringOf(node);
    if (!drawnBy) {
      return `${pathOf(node)} "${name(node).slice(0, 20)}" no ring`;
    }
    const {host, style} = drawnBy;
    const reach = parseFloat(style.outlineOffset) + parseFloat(style.outlineWidth);
    const low = ringContrast(drawnBy, reach);
    const faults = [low < least.ring ? "too pale" : "", ...cutters(host, reach).slice(0, 1).map((one) => `cut by ${one}`), ...(reach <= 0 ? innerFaults(style) : [])].filter(Boolean);
    return faults.length ? `${pathOf(node)} "${name(node).slice(0, 20)}" ${low.toFixed(2)} ${faults.join(", ")}` : null;
  };

  const focus = async () => {
    const shown = await ready();
    const controls = all('#head a[href], #head button, #head summary, #main a[href], #main button, #main summary, #main select, #main input:not([type="hidden"]), #main textarea, #main [tabindex="0"], .dock button, .dock summary, .dock input')
      .filter((node) => seen(node) && !off(node)).map(boxed).filter(inView);
    const found = [];
    let measured = 0;
    let inside = 0;
    for (const {node} of controls) {
      node.focus({preventScroll: true});
      if (document.activeElement !== node || !node.matches(":focus-visible")) {
        continue;
      }
      measured += 1;
      inside += node.closest("#main") ? 1 : 0;
      found.push(ringFault(node));
    }
    document.activeElement.blur();
    return {shown, measured, inside, weak: [...new Set(found.filter(Boolean))]};
  };

  const picked = async () => {
    const shown = await ready();
    (await until(() => all("#main .task-pick").find(seen), 8000)).click();
    await until(() => document.querySelector("#bulk-value:not(:disabled)"), 8000);
    await openTaskMenu("task-actions");
    const send = await until(() => {
      const button = document.querySelector("#bulk-value");
      button.focus({preventScroll: true});
      return button.matches(":focus-visible") ? button : null;
    }, 8000);
    return {shown, measured: Number(Boolean(send)), weak: send ? [ringFault(send)].filter(Boolean) : []};
  };

  /**
   * @returns {Promise<{shown: boolean, measured: number, weak: string[]}>} the tiles pinned to Home whose ring fails.
   */
  const pinned = async () => {
    const shown = await ready();
    await ViewStore.update("home.pins", () => [{kind: "panel", id: "stream", w: 6, h: 4}, {kind: "panel", id: "radio-log", w: 6, h: 4}]);
    await until(() => all("#main .home-tile").filter(seen).length === 2, 8000);
    await ready();
    const found = all("#main .home-tile").filter(seen).flatMap((tile) => {
      tile.focus({preventScroll: true});
      return tile.matches(":focus-visible") ? [ringFault(tile)] : [];
    });
    return {shown, measured: found.length, weak: found.filter(Boolean)};
  };

  /**
   * @returns {Promise<Object<string, {focused: boolean, ring: boolean, lines: number, covered: number}>>} of a link that wrapped
   * below a line of its own text, in a Markdown view and in plain text with an address: how many lines of that text a solid band
   * around the focused link covers.
   */
  const prose = async () => {
    await ready();
    const words = "Words that fill the first line of this item and wrap before ";
    const written = document.createElement("li");
    written.append(words, Object.assign(document.createElement("a"), {href: "#home", textContent: "the linked words"}), ".");
    const view = Object.assign(document.createElement("div"), {className: "md-view"});
    view.append(document.createElement("ul"));
    view.firstChild.append(written);
    const plain = document.createElement("div");
    plain.append(...UrlLinks.nodes(document, `${words}https://example.org/a and more.`));
    const found = {};
    for (const [kind, box] of [["markdown", view], ["address", plain]]) {
      box.style.width = "220px";
      document.getElementById("main").prepend(box);
      const link = box.querySelector("a");
      link.focus({preventScroll: true});
      await until(() => !moving(), 4000);
      const style = getComputedStyle(link);
      const spread = Math.max(0, ...shadows(style).filter((one) => one.tone[3] >= 0.5).map((one) => one.spread));
      const before = document.createRange();
      before.selectNodeContents(link.previousSibling);
      const lines = [...before.getClientRects()];
      const covered = spread ? lines.filter((line) => [...link.getClientRects()].some((one) => line.bottom > one.top - spread + 0.5 && line.top < one.bottom + spread - 0.5 && line.right > one.left - spread + 0.5 && line.left < one.right + spread - 0.5)) : [];
      found[kind] = {focused: document.activeElement === link && link.matches(":focus-visible"), ring: style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 1.5, lines: lines.length, covered: covered.length};
      box.remove();
    }
    return found;
  };

  /**
   * @returns {Promise<{measured: number, banded: string[], weak: string[]}>} of stand-ins for controls the
   * page only draws on demand: those that mark their focus in their own way and still get the solid band, and those whose ring fails.
   */
  const demanded = async () => {
    await ready();
    const made = (tag, className, ...inside) => {
      const node = Object.assign(document.createElement(tag), {className});
      node.append(...inside);
      return node;
    };
    const quiet = [made("button", "linkish mention", "@Docs"), made("button", "match-act", "Accept"), made("button", "ctx-item", "Copy")];
    const inner = [made("button", "mic-chip-drop", "x"), made("button", "row-stop", "a row"), made("button", "acc-cell", "a cell"), made("button", "console-out", "a line")];
    const head = made("summary", "diff-head", "a changed file");
    const allow = made("button", "allow-class", "any word");
    const outer = [made("button", "notice-all", "Close all"), made("button", "rows-mark row-stop", "a mark")];
    const stage = made("div", "stage", ...quiet, made("section", "diff-file", made("details", "", head)), made("div", "allow-chip-menu", allow), ...inner, ...outer);
    document.getElementById("main").prepend(stage);
    const read = (nodes, fault) => nodes.flatMap((node) => {
      node.focus({preventScroll: true});
      return document.activeElement === node && node.matches(":focus-visible") ? [fault(node)] : [];
    });
    const banded = read([...quiet, ...inner], (node) => (solidBand(getComputedStyle(node)) ? tagOf(node) : null));
    const weak = read([head, allow, ...outer], ringFault);
    stage.remove();
    return {measured: banded.length + weak.length, banded: banded.filter(Boolean), weak: weak.filter(Boolean)};
  };

  /**
   * @returns {Promise<{dots: number, weak: string[]}>} the page dots whose fill, or else outline, does not stand out from what they lie on (WCAG 1.4.11).
   */
  const dots = async () => {
    await ready();
    const found = all("#main .leaf-pager-dot").filter(seen);
    return {
      dots: found.length,
      weak: found.map((node) => {
        const style = getComputedStyle(node);
        const fill = rgba(style.backgroundColor);
        const [low] = range(fill[3] >= 0.999 ? fill : rgba(style.borderTopColor), backdrop(node.parentElement));
        return low < least.ring ? `${pathOf(node)} ${low.toFixed(2)}` : null;
      }).filter(Boolean),
    };
  };

  return {sky, filled, held, spot, hovered, targets, focus, picked, pinned, prose, demanded, dots};
};
