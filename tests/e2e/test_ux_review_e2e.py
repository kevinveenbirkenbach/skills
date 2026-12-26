"""UX review: one test per fix; each measures what the operator sees in Chromium and fails without its fix."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-ux-review-shots")
DESK = (1366, 768)
PHONE = (390, 844)
THEMES = ("dark", "light")
TEXT_AA = 4.5
LARGE_AA = 3
RING_AA = 3
TARGET = 24
SKY_VIEWS = ("#tasks/operator", "#tasks/list", "#tasks/board", "#tasks/rasci", "#tasks/gantt", "#tasks/burn", "#tasks/graph", "#tasks/repos", "#rules/keys")
FILLED_VIEWS = ("#home", "#radio", "#rules/rules", "#tasks/operator")
TARGET_VIEWS = ("#home", "#tasks/operator", "#tasks/board")
FOCUS_VIEWS = ("#home", "#tasks/operator", "#tasks/board", "#tasks/burn", "#rules/keys", "#radio", "#artifacts/tree")
LOOK = r"""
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
  // Every colour the sky canvas can show behind the page, read from the page's own table.
  const skies = Ambience.SKY.flatMap(([, top, bottom]) => [rgba(top), rgba(bottom)]);
  // What a node is painted on: its own and its ancestors' background colours, composited; alpha < 1 lets the sky through.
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
  // The lowest and highest contrast of a colour on a backdrop over every sky.
  const range = (ink, behind) => {
    const found = (behind[3] >= 0.999 ? [behind] : skies.map((sky) => over(behind, sky))).map((ground) => ratio(over(ink, ground), ground));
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
    const colour = rgba(style.color);
    const size = parseFloat(style.fontSize);
    return {ink: [...colour.slice(0, 3), colour[3] * faded(node)], need: size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700) ? @LARGE@ : @TEXT@};
  };
  // The outer shadows of a style: how far each spreads, blurs and shifts, and its tone.
  const shadows = (style) => (style.boxShadow === "none" ? [] : style.boxShadow.split(/,(?![^(]*\))/)).map((part) => part.trim()).filter((part) => !part.includes("inset")).map((part) => {
    const lengths = (part.replace(/(rgba?|color|oklab|oklch|lab|hsl)a?\([^)]*\)/, "").match(/-?[\d.]+px/g) || []).map(parseFloat);
    const tone = part.match(/(rgba?|color|oklab|oklch|lab|hsl)a?\([^)]*\)/);
    return {spread: lengths[3] || 0, blur: lengths[2] || 0, away: Math.hypot(lengths[0] || 0, lengths[1] || 0), tone: tone ? rgba(tone[0]) : [0, 0, 0, 0]};
  });
  const ready = async () => {
    const shown = await screenShown(8000);
    await sleep(700);
    return Boolean(shown);
  };
"""
SKY = """(async () => {@HELPERS@@LOOK@
  const shown = await ready();
  const main = document.getElementById("main");
  // Text stands bare unless it lies on a small fill of its own, as on a pill, a key or a letter tile.
  const bare = (node) => {
    for (let up = node; up && up !== main; up = up.parentElement) {
      if (rgba(getComputedStyle(up).backgroundColor)[3] > 0 && up.getBoundingClientRect().width < main.clientWidth / 2) {
        return false;
      }
    }
    return true;
  };
  // A legend entry that is switched off is struck through and dimmed on purpose.
  const texts = worded(main).filter((node) => !node.closest('.legend-chip[aria-pressed="false"]'));
  // Text fails when the sky decides, reading on one sky and not on another, and bare text also when it reads on none.
  const weak = texts.map((node) => {
    const {ink, need} = inkOf(node);
    const [low, high] = range(ink, backdrop(node));
    return low < need && (high >= need || bare(node)) ? `${pathOf(node)} "${text(node).slice(0, 24)}" ${low.toFixed(2)}` : null;
  }).filter(Boolean);
  return {shown, measured: texts.length, weak};
})()"""
FILLED = """(async () => {@HELPERS@@LOOK@
  const shown = await ready();
  // Buttons, badges and the alarm banner that paint their own opaque colour: their words against that colour.
  const filled = all('button, summary, a, .badge, .banner .text').filter((node) => seen(node) && !off(node) && text(node)).filter((node) => {
    const own = rgba(getComputedStyle(node.matches(".banner .text") ? node.closest(".banner") : node).backgroundColor);
    return own[3] >= 0.999;
  });
  const weak = filled.flatMap((holder) => worded(holder).filter((node) => node === holder || !rgba(getComputedStyle(node).backgroundColor)[3]).map((node) => {
    const {ink, need} = inkOf(node);
    const [low] = range(ink, backdrop(node));
    return low < need ? `${pathOf(node)} "${text(node).slice(0, 24)}" ${low.toFixed(2)}` : null;
  })).filter(Boolean);
  return {shown, measured: filled.length, weak};
})()"""
SPOT = """(async () => {@HELPERS@@LOOK@
  await ready();
  // Where the pointer has to go: the middle of the first button of a banner.
  const box = all(".banner .btn").filter(seen)[0].getBoundingClientRect();
  return [Math.round(box.left + box.width / 2), Math.round(box.top + box.height / 2)];
})()"""
HOVERED = """(async () => {@HELPERS@@LOOK@
  await ready();
  // The banner button under the pointer: its words against the fill it takes there.
  const under = all(".banner .btn").filter((node) => node.matches(":hover"));
  return {
    hovered: under.length,
    weak: under.flatMap((holder) => worded(holder).map((node) => {
      const {ink, need} = inkOf(node);
      const [low] = range(ink, backdrop(node));
      return low < need ? `${pathOf(node)} "${text(node).slice(0, 24)}" ${low.toFixed(2)}` : null;
    })).filter(Boolean),
  };
})()"""
TARGETS = """(async () => {@HELPERS@@LOOK@
  const shown = await ready();
  // WCAG 2.5.8: a target is @TARGET@ px in both directions, or a @TARGET@ px circle on its centre touches no other target
  // and no other small target's circle; a link in a sentence and a native checkbox or radio keep their own size.
  const controls = all('a[href], button, summary, select, input:not([type="hidden"]), textarea, [role="button"], [role="tab"], [tabindex]:not([tabindex="-1"])').filter((node) => seen(node) && !off(node))
    .filter((node) => !(node.matches("a") && getComputedStyle(node).display === "inline" && node.parentElement.textContent.trim() !== text(node)))
    .filter((node) => !(node.matches('input[type="checkbox"], input[type="radio"]') && getComputedStyle(node).appearance !== "none"));
  const boxes = controls.map((node) => ({node, box: node.getBoundingClientRect()})).filter(({box}) => box.width > 0 && box.height > 0 && box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth);
  const small = ({box}) => box.width < @TARGET@ - 0.5 || box.height < @TARGET@ - 0.5;
  const centre = ({box}) => [box.left + box.width / 2, box.top + box.height / 2];
  const reach = (one, other) => {
    const [x, y] = centre(one);
    if (small(other)) {
      const [ox, oy] = centre(other);
      return Math.hypot(x - ox, y - oy) < @TARGET@;
    }
    const dx = Math.max(other.box.left - x, 0, x - other.box.right);
    const dy = Math.max(other.box.top - y, 0, y - other.box.bottom);
    return Math.hypot(dx, dy) < @TARGET@ / 2;
  };
  const weak = boxes.filter(small).filter((one) => boxes.some((other) => other !== one && !one.node.contains(other.node) && !other.node.contains(one.node) && reach(one, other)))
    .map(({node, box}) => `${pathOf(node)} "${name(node).slice(0, 24)}" ${Math.round(box.width)}x${Math.round(box.height)}`);
  return {shown, measured: boxes.length, inside: boxes.filter(({node}) => node.closest("#main")).length, weak};
})()"""
FOCUS = """(async () => {@HELPERS@@LOOK@
  const shown = await ready();
  // The ring of each focused control: its colour against what lies around it, and whether a clipping ancestor cuts it.
  const controls = all('#head a[href], #head button, #head summary, #main a[href], #main button, #main summary, #main select, #main input:not([type="hidden"]), #main textarea, #main [tabindex="0"], .dock button, .dock summary, .dock input')
    .filter((node) => seen(node) && !off(node)).filter((node) => {
      const box = node.getBoundingClientRect();
      return box.width > 0 && box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth;
    });
  const found = [];
  let measured = 0;
  let inside = 0;
  for (const node of controls) {
    node.focus({preventScroll: true});
    if (document.activeElement !== node || !node.matches(":focus-visible")) {
      continue;
    }
    measured += 1;
    inside += node.closest("#main") ? 1 : 0;
    // The ring may be drawn by the control or, for a field in a frame or a face in a button, by a box around or inside it.
    const hosts = [node, ...all("*", node), ...[node.parentElement, node.parentElement && node.parentElement.parentElement].filter(Boolean)];
    const rings = hosts.map((host) => ({host, style: getComputedStyle(host)})).filter(({style}) => style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 1.5 && rgba(style.outlineColor)[3] > 0.5);
    if (!rings.length) {
      found.push(`${pathOf(node)} "${name(node).slice(0, 20)}" no ring`);
      continue;
    }
    const {host, style} = rings[0];
    const colour = rgba(style.outlineColor);
    const width = parseFloat(style.outlineWidth);
    const offset = parseFloat(style.outlineOffset);
    const box = host.getBoundingClientRect();
    const reach = offset + width;
    const ring = {left: box.left - reach, top: box.top - reach, right: box.right + reach, bottom: box.bottom + reach};
    // A solid second ring outside the outline is what the outline is seen against; else the backdrop around or inside the box.
    const halo = shadows(style).find((one) => one.blur === 0 && one.away === 0 && one.spread >= reach + 1 && one.tone[3] >= 0.999);
    const low = reach <= 0 ? range(colour, backdrop(host))[0] : halo ? ratio(colour, halo.tone) : range(colour, backdrop(host.parentElement))[0];
    const cut = [];
    for (let up = host.parentElement; up && up !== document.documentElement; up = up.parentElement) {
      const flow = getComputedStyle(up);
      if (flow.overflowX === "visible" && flow.overflowY === "visible") {
        continue;
      }
      const clip = up.getBoundingClientRect();
      const sides = [flow.overflowX !== "visible" && ring.left < clip.left - 0.5, flow.overflowY !== "visible" && ring.top < clip.top - 0.5, flow.overflowX !== "visible" && ring.right > clip.right + 0.5, flow.overflowY !== "visible" && ring.bottom > clip.bottom + 0.5];
      const inside = box.left >= clip.left - 0.5 && box.top >= clip.top - 0.5 && box.right <= clip.right + 0.5 && box.bottom <= clip.bottom + 0.5;
      if (inside && sides.some(Boolean)) {
        cut.push(tagOf(up));
      }
    }
    if (low < @RING@ || cut.length) {
      found.push(`${pathOf(node)} "${name(node).slice(0, 20)}" ${low.toFixed(2)}${cut.length ? ` cut by ${cut[0]}` : ""}`);
    }
  }
  document.activeElement.blur();
  return {shown, measured, inside, weak: [...new Set(found)]};
})()"""
PROSE = """(async () => {@HELPERS@@LOOK@
  await ready();
  // A list item as the Markdown view builds it, so narrow that its link stands below a line of its own text.
  const link = Object.assign(document.createElement("a"), {href: "#home", textContent: "the linked words"});
  const item = document.createElement("li");
  item.append("Words that fill the first line of this item and wrap before ", link, ".");
  const view = Object.assign(document.createElement("div"), {className: "md-view"});
  view.style.width = "220px";
  view.append(document.createElement("ul"));
  view.firstChild.append(item);
  document.getElementById("main").prepend(view);
  link.focus({preventScroll: true});
  await sleep(300);
  const style = getComputedStyle(link);
  // A solid shadow paints its spread around every line box of the link, over the words that stand there.
  const spread = Math.max(0, ...shadows(style).filter((one) => one.tone[3] >= 0.5).map((one) => one.spread));
  const words = document.createRange();
  words.selectNodeContents(item.firstChild);
  const lines = [...words.getClientRects()];
  const covered = spread ? lines.filter((line) => [...link.getClientRects()].some((box) => line.bottom > box.top - spread + 0.5 && line.top < box.bottom + spread - 0.5 && line.right > box.left - spread + 0.5 && line.left < box.right + spread - 0.5)) : [];
  const found = {focused: document.activeElement === link && link.matches(":focus-visible"), ring: style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 1.5, lines: lines.length, covered: covered.length};
  view.remove();
  return found;
})()"""
DOTS = """(async () => {@HELPERS@@LOOK@
  await ready();
  // WCAG 1.4.11: what makes a page dot a control, its fill or else its outline, stands out from what it lies on.
  const dots = all("#main .leaf-pager-dot").filter(seen);
  return {
    dots: dots.length,
    weak: dots.map((node) => {
      const style = getComputedStyle(node);
      const fill = rgba(style.backgroundColor);
      const [low] = range(fill[3] >= 0.999 ? fill : rgba(style.borderTopColor), backdrop(node.parentElement));
      return low < @RING@ ? `${pathOf(node)} ${low.toFixed(2)}` : null;
    }).filter(Boolean),
  };
})()"""


def probe(source: str) -> str:
    """Args:
        source: a probe of this module.

    Returns:
        It with the kit's helpers, the colour helpers and the thresholds filled in.
    """
    filled = source.replace("@LOOK@", LOOK).replace("@HELPERS@", base.HELPERS)
    for mark, value in (("@TEXT@", TEXT_AA), ("@LARGE@", LARGE_AA), ("@RING@", RING_AA), ("@TARGET@", TARGET)):
        filled = filled.replace(mark, str(value))
    return filled


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestUxReview(base.OrchestratorE2ECase):
    def theme(self, name: str) -> None:
        hub = self.httpd.hub
        hub.settings.put({**hub.settings.get(), "theme": name}, hub.settings.get())

    def walk(self, name: str, views: tuple[str, ...], size: tuple[int, int], source: str, keys: list[str] | None = None, hover: list[int] | None = None) -> dict[str, object]:
        """Args:
            name: what the run is called in its file and its addresses.
            views: the screens to open, as hashes.
            size: the viewport, width and height.
            source: the probe each screen runs.
            keys: keys pressed before the probe, so the page is in keyboard mode.
            hover: where the pointer rests before the probe, x and y.

        Returns:
            Per screen what its probe returned.
        """
        width, height = size
        steps = [{"width": width, "height": height, "url": f"{self.base}?{name}-{index}{view}", "wait": 1200, "keys": keys or [], "hover": hover, "probe": probe(source), "shot": None} for index, view in enumerate(views)]
        data = self.drive(steps, None)
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / f"ux-review-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        return dict(zip(views, data["results"], strict=True))

    def sound(self, found: dict[str, object], view: str = "") -> None:
        """
        Args:
            found: what a probe saw on one view: whether the screen came up, how much it measured and what failed.
            view: the view, for a probe that also counts what it measured inside the view's own area.

        A check that measured nothing proves nothing, so the screen has to be up and at least one thing measured. A Home
        without pins holds no control of its own; there the head and the dock are what is measured.
        """
        self.assertTrue(found["shown"], found)
        self.assertGreaterEqual(found["measured"], 1, found)
        if "inside" in found and view != "#home":
            self.assertGreaterEqual(found["inside"], 1, found)
        self.assertEqual(found["weak"], [], found)

    def test_text_keeps_its_contrast_on_every_sky(self):
        for theme in THEMES:
            self.theme(theme)
            for size in (DESK, PHONE):
                for view, found in self.walk(f"sky-{theme}-{size[0]}", SKY_VIEWS, size, SKY).items():
                    with self.subTest(theme=theme, width=size[0], view=view):
                        self.sound(found)

    def test_filled_controls_keep_their_words_readable(self):
        for theme in THEMES:
            self.theme(theme)
            for view, found in self.walk(f"filled-{theme}", FILLED_VIEWS, DESK, FILLED).items():
                with self.subTest(theme=theme, view=view):
                    self.sound(found)
            spot = self.walk(f"spot-{theme}", ("#home",), DESK, SPOT)["#home"]
            found = self.walk(f"hover-{theme}", ("#home",), DESK, HOVERED, hover=spot)["#home"]
            with self.subTest(theme=theme, view="banner button under the pointer"):
                self.assertEqual(found, {"hovered": 1, "weak": []})

    def test_small_controls_keep_room_to_hit(self):
        for size in (DESK, PHONE):
            for view, found in self.walk(f"targets-{size[0]}", TARGET_VIEWS, size, TARGETS).items():
                with self.subTest(width=size[0], view=view):
                    self.sound(found, view)

    def test_page_dots_show_on_what_they_lie_on(self):
        for theme in THEMES:
            self.theme(theme)
            found = self.walk(f"dots-{theme}", ("#tasks/board",), DESK, DOTS)["#tasks/board"]
            with self.subTest(theme=theme):
                self.assertGreaterEqual(found["dots"], 2, found)
                self.assertEqual(found["weak"], [], found)

    def test_focus_ring_shows_on_panel_banner_and_sky(self):
        for theme in THEMES:
            self.theme(theme)
            for size in (DESK, PHONE):
                for view, found in self.walk(f"focus-{theme}-{size[0]}", FOCUS_VIEWS, size, FOCUS, ["Tab"]).items():
                    with self.subTest(theme=theme, width=size[0], view=view):
                        self.sound(found, view)

    def test_focused_link_leaves_the_words_around_it(self):
        found = self.walk("prose", ("#home",), DESK, PROSE, ["Tab"])["#home"]
        self.assertTrue(found["focused"] and found["ring"], found)
        self.assertGreaterEqual(found["lines"], 2, found)
        self.assertEqual(found["covered"], 0, found)
