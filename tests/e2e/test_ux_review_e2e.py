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
SKY_VIEWS = ("#tasks/operator", "#tasks/list", "#tasks/board", "#tasks/rasci", "#tasks/gantt", "#tasks/burn", "#rules/keys")
FILLED_VIEWS = ("#home", "#radio", "#rules/rules", "#tasks/operator")
TARGET_VIEWS = ("#home", "#tasks/operator", "#tasks/board")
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
  const ready = async () => {
    await screenShown(8000);
    await sleep(700);
  };
"""
SKY = """(async () => {@HELPERS@@LOOK@
  await ready();
  // Text fails here when the sky decides: it reads on one sky and falls under its contrast on another.
  return worded(document.getElementById("main")).map((node) => {
    const {ink, need} = inkOf(node);
    const [low, high] = range(ink, backdrop(node));
    return low < need && high >= need ? `${pathOf(node)} "${text(node).slice(0, 24)}" ${low.toFixed(2)}` : null;
  }).filter(Boolean);
})()"""
FILLED = """(async () => {@HELPERS@@LOOK@
  await ready();
  // Buttons, badges and the alarm banner that paint their own opaque colour: their words against that colour.
  const filled = all('button, summary, a, .badge, .banner .text').filter((node) => seen(node) && !off(node) && text(node)).filter((node) => {
    const own = rgba(getComputedStyle(node.matches(".banner .text") ? node.closest(".banner") : node).backgroundColor);
    return own[3] >= 0.999;
  });
  return filled.flatMap((holder) => worded(holder).filter((node) => node === holder || !rgba(getComputedStyle(node).backgroundColor)[3]).map((node) => {
    const {ink, need} = inkOf(node);
    const [low] = range(ink, backdrop(node));
    return low < need ? `${pathOf(node)} "${text(node).slice(0, 24)}" ${low.toFixed(2)}` : null;
  })).filter(Boolean);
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
  await ready();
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
  return boxes.filter(small).filter((one) => boxes.some((other) => other !== one && !one.node.contains(other.node) && !other.node.contains(one.node) && reach(one, other)))
    .map(({node, box}) => `${pathOf(node)} "${name(node).slice(0, 24)}" ${Math.round(box.width)}x${Math.round(box.height)}`);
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

    def test_text_keeps_its_contrast_on_every_sky(self):
        for theme in THEMES:
            self.theme(theme)
            for size in (DESK, PHONE):
                for view, found in self.walk(f"sky-{theme}-{size[0]}", SKY_VIEWS, size, SKY).items():
                    with self.subTest(theme=theme, width=size[0], view=view):
                        self.assertEqual(found, [])

    def test_filled_controls_keep_their_words_readable(self):
        for theme in THEMES:
            self.theme(theme)
            for view, found in self.walk(f"filled-{theme}", FILLED_VIEWS, DESK, FILLED).items():
                with self.subTest(theme=theme, view=view):
                    self.assertEqual(found, [])
            spot = self.walk(f"spot-{theme}", ("#home",), DESK, SPOT)["#home"]
            found = self.walk(f"hover-{theme}", ("#home",), DESK, HOVERED, hover=spot)["#home"]
            with self.subTest(theme=theme, view="banner button under the pointer"):
                self.assertEqual(found, {"hovered": 1, "weak": []})

    def test_small_controls_keep_room_to_hit(self):
        for size in (DESK, PHONE):
            for view, found in self.walk(f"targets-{size[0]}", TARGET_VIEWS, size, TARGETS).items():
                with self.subTest(width=size[0], view=view):
                    self.assertEqual(found, [])
