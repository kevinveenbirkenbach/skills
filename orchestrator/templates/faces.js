const Faces = (() => {
  "use strict";
  const SIZE = 40;
  const VIEW = "1 1 38 38";
  const INK = "#282b2b";
  const PAPER = "#f6ecda";
  const LIFT = 0.9;
  const DEPTH = 0.26;
  const round = (value) => Math.round(value * 100) / 100;
  const same = (value) => value;
  const tone = (hex, share) => `#${[1, 3, 5].map((at) => Math.round(parseInt(hex.slice(at, at + 2), 16) * (1 - share) + parseInt(INK.slice(at, at + 2), 16) * share).toString(16).padStart(2, "0")).join("")}`;
  const polar = (cx, cy, rx, ry, angle, scale) => `${round(cx + rx * scale * Math.cos(angle * Math.PI / 180))} ${round(cy + ry * scale * Math.sin(angle * Math.PI / 180))}`;
  const arc = (cx, cy, rx, ry, from, to, steps) => {
    const step = (to - from) / steps;
    const bulge = 1 / Math.cos(step * Math.PI / 360);
    return Array.from({length: steps}, (_, index) => ` Q${polar(cx, cy, rx, ry, from + step * (index + 0.5), bulge)} ${polar(cx, cy, rx, ry, from + step * (index + 1), 1)}`).join("");
  };
  const dome = (cx, cy, rx, ry, from, to, steps) => `M${polar(cx, cy, rx, ry, from, 1)}${arc(cx, cy, rx, ry, from, to, steps)}`;
  const ring = (cx, cy, outer, inner) => `${dome(cx, cy, outer, outer, 0, 360, 8)} Z ${dome(cx, cy, inner, inner, 360, 0, 8)} Z`;
  const band = (cx, cy, rx, ry, from, to, width) => {
    const half = width / 2;
    const end = (angle) => [cx + rx * Math.cos(angle * Math.PI / 180), cy + ry * Math.sin(angle * Math.PI / 180)];
    const [fx, fy] = end(from);
    const [tx, ty] = end(to);
    return `${dome(cx, cy, rx + half, ry + half, from, to, 4)}${arc(tx, ty, half, half, to, to + 180, 2)}${arc(cx, cy, rx - half, ry - half, to, from, 4)}${arc(fx, fy, half, half, from + 180, from + 360, 2)} Z`;
  };
  const bar = (x1, y1, x2, y2, width) => {
    const angle = Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI;
    const half = width / 2;
    return `M${polar(x1, y1, half, half, angle - 90, 1)} L${polar(x2, y2, half, half, angle - 90, 1)}${arc(x2, y2, half, half, angle - 90, angle + 90, 2)} L${polar(x1, y1, half, half, angle + 90, 1)}${arc(x1, y1, half, half, angle + 90, angle + 270, 2)} Z`;
  };
  const oval = (cx, cy, rx, ry, fill) => ["ellipse", {cx, cy, rx, ry, fill}];
  const box = (x, y, width, height, rx, fill) => ["rect", {x, y, width, height, rx, fill}];
  const cut = (d, fill) => ["path", {d, fill}];

  /**
   * @param part - an [tag, attributes] part; a path may hold only commands whose numbers come in x y pairs (M L Q C Z).
   * @param x - maps an x coordinate.
   * @param y - maps a y coordinate.
   * @returns a copy of part with its geometry mapped.
   */
  const moved = ([tag, at], x, y) => {
    if (tag === "path") {
      let index = 0;
      return [tag, {...at, d: at.d.replace(/-?\d+(?:\.\d+)?/g, (number) => String(round((index++ % 2 ? y : x)(Number(number)))))}];
    }
    if (tag === "rect") {
      return [tag, {...at, x: round(Math.min(x(at.x), x(at.x + at.width))), y: round(y(at.y))}];
    }
    return [tag, {...at, cx: round(x(at.cx)), cy: round(y(at.cy))}];
  };
  const shadow = (part) => {
    const [tag, at] = moved(part, same, (y) => y + LIFT);
    return [tag, {...at, fill: INK, opacity: DEPTH}];
  };
  const raised = (...parts) => parts.flatMap((part) => [shadow(part), part]);
  const both = (...parts) => [...parts, ...parts.map((part) => moved(part, (x) => SIZE - x, same))];

  const glints = (dx, dy, r) => [oval(14 + dx, 21.4 + dy, r, r, PAPER), oval(26 + dx, 21.4 + dy, r, r, PAPER)];
  const crown = Array.from({length: 17}, (_, index) => (index % 2 ? polar(20, 20, 17.6, 17.6, 190 + index * 10, 1) : polar(20, 20.8, 16.2, 16.2, 190 + index * 10, 1))).join(" L");
  const SHAPES = [
    ["ellipse", {cx: 20, cy: 20.8, rx: 15.6, ry: 15.6}],
    ["ellipse", {cx: 20, cy: 21.4, rx: 12.2, ry: 15.4}],
    ["rect", {x: 5.6, y: 6.4, width: 28.8, height: 28.8, rx: 9}],
    ["ellipse", {cx: 20, cy: 21, rx: 17.4, ry: 13}],
  ];
  const COLOURS = ["#efdcbc", "#e8a97c", "#c47e5e", "#9c6b4e", "#e9bc5f", "#94c2b4", "#b9a1c6"];
  const BACKS = COLOURS.map((colour) => tone(colour, 0.3));
  const EYES = [
    [...both(oval(14, 21.4, 2.5, 2.5, INK)), ...glints(-0.8, -0.9, 0.8)],
    [...both(oval(14, 21.4, 1.8, 3, INK)), ...glints(-0.5, -1.3, 0.6)],
    both(cut(band(14, 23.4, 3, 2.8, 200, 340, 1.6), INK)),
    both(cut(band(14, 20, 2.9, 2.2, 20, 160, 1.5), INK)),
    [...both(...raised(oval(14, 21.4, 3.6, 3.8, PAPER)), oval(14, 21.8, 2, 2.2, INK)), ...glints(-0.7, -0.5, 0.7)],
  ];
  const BROWS = [
    [],
    both(box(11.2, 15.4, 5.6, 1.5, 0.75, INK)),
    both(cut(band(14, 19.2, 3, 2.8, 205, 335, 1.4), INK)),
    both(cut(bar(11.4, 15.8, 16.6, 16.6, 1.5), INK)),
  ];
  const MOUTHS = [
    cut("M16 27.6 Q20 28.6 24 27.6 Q24 32.4 20 32.4 Q16 32.4 16 27.6 Z", INK),
    oval(20, 29.4, 2, 2.3, INK),
    cut(band(20, 24.8, 5.6, 4.6, 30, 150, 1.9), INK),
    box(16.2, 28.6, 7.6, 1.8, 0.9, INK),
    cut(band(19.2, 24.4, 5.2, 4.4, 20, 125, 1.8), INK),
  ];
  const HAIR = [
    [],
    raised(cut(`${dome(20, 21, 16.6, 17.4, 172, 368, 8)} Q34.6 21.6 33.4 17.8 Q32.4 14.2 29.2 12.2 Q22 14.6 14 13.6 Q11.4 14.2 10.4 15.8 Q7.4 16.4 6.6 17.8 Q5.4 21.6 3.56 23.42 Z`, "#3f3439")),
    raised(cut(`M4.6 22.6 L${crown} L35.4 22.6 L32.6 17.6 Q31.8 14.6 29.6 12.8 L27.8 14.2 L25.8 11.8 L23.9 14.2 L21.9 11.8 L20 14.2 L18.1 11.8 L16.1 14.2 L14.2 11.8 L12.2 14.2 L10.4 12.8 Q8.2 14.6 7.4 17.6 Z`, "#d6a046")),
    raised(cut(`${dome(20, 13.4, 15, 9.8, 180, 360, 8)} Q20 11.4 5 13.4 Z`, "#3b6b7c"), box(19.4, 4.2, 1.2, 7.6, 0.6, "#2c5361"), cut("M4.8 12.4 Q20 8.2 35.2 12.4 Q36.6 15 33.6 15.3 Q20 12.6 6.4 15.3 Q3.4 15 4.8 12.4 Z", "#2c5361"), oval(20, 4.2, 1.7, 1, "#2c5361")),
    raised(cut(`${dome(20, 14, 15, 9.8, 180, 360, 8)} Z`, "#c4583f"), box(4.6, 10.4, 30.8, 4.2, 2.1, "#9f4433"), oval(20, 4.6, 2.4, 2.2, PAPER)),
    raised(cut(`${dome(20, 21, 16.6, 17.4, 158, 382, 10)} Q33.6 29.8 31.6 27.4 Q32.6 15.4 25.8 13 Q21.6 12.4 20 9.6 Q18.4 12.4 14.2 13 Q7.4 15.4 8.4 27.4 Q6.4 29.8 4.61 27.52 Z`, "#6e4631"), oval(20, 5.4, 3.6, 3, "#6e4631")),
  ];
  const EXTRAS = [
    [],
    raised(cut(`${ring(14, 21.4, 4.3, 3.4)} ${ring(26, 21.4, 4.3, 3.4)}`, "#473d46"), box(18.3, 20.9, 3.4, 1, 0.5, "#473d46")),
    both(oval(11.4, 26.4, 2.5, 1.6, "#e2826f")),
    [...raised(cut("M5.6 26.4 Q6.8 31 12.6 31.2 L12.6 29.9 Q8 29.8 7.2 26.4 Z", "#473d46")), ...both(...raised(oval(5.4, 22.6, 2.6, 4.4, "#d5944b")), oval(5.4, 22.6, 1.2, 2.6, "#a8692e")), ...raised(oval(13.2, 30.6, 1.5, 1.3, INK))],
    both(...[[10.4, 25.6], [12.4, 26.4], [11, 27.6]].map(([cx, cy]) => ["ellipse", {cx, cy, rx: 0.9, ry: 0.9, fill: INK, opacity: 0.38}])),
  ];
  const ATTRIBUTES = {shape: SHAPES, colour: COLOURS, eyes: EYES, brows: BROWS, mouth: MOUTHS, hair: HAIR, accessory: EXTRAS};
  const COUNTS = Object.fromEntries(Object.entries(ATTRIBUTES).map(([name, list]) => [name, list.length]));
  const COMBINATIONS = Object.values(COUNTS).reduce((product, count) => product * count, 1);

  /**
   * @param text - any value; String() turns it into text, read code point by code point.
   * @returns the unsigned 32-bit FNV-1a hash of text, mixed by the murmur3 finalizer; of() takes every pick from it.
   */
  function hash(text) {
    let value = 2166136261;
    for (const char of String(text)) {
      value = Math.imul(value ^ char.codePointAt(0), 16777619);
    }
    value = Math.imul(value ^ (value >>> 16), 0x85ebca6b);
    value = Math.imul(value ^ (value >>> 13), 0xc2b2ae35);
    return (value ^ (value >>> 16)) >>> 0;
  }

  /**
   * @param id - a stable key; the hub passes an agent's session id, name:<name> for an agent without a session, or a
   * person's key.
   * @returns {pick, parts, view}: pick holds the variant index of every attribute in ATTRIBUTES order; parts lists the
   * [tag, attributes] SVG children of a 0 0 SIZE SIZE view box from back to front, the first a disc filling the box, the
   * mouth carrying class "mouth"; view the square view box of a round avatar, the same for every face, inside which the
   * circle shows every part.
   */
  function of(id) {
    let rest = hash(id);
    const pick = {};
    for (const [name, count] of Object.entries(COUNTS)) {
      pick[name] = rest % count;
      rest = Math.floor(rest / count);
    }
    const [tag, plate] = SHAPES[pick.shape];
    const [mouth, lips] = MOUTHS[pick.mouth];
    const parts = [
      ["ellipse", {cx: SIZE / 2, cy: SIZE / 2, rx: SIZE / 2, ry: SIZE / 2, fill: BACKS[pick.colour]}],
      ...raised([tag, {...plate, fill: COLOURS[pick.colour]}]),
      ...HAIR[pick.hair],
      ...EYES[pick.eyes],
      ...BROWS[pick.brows],
      [mouth, {...lips, class: "mouth"}],
      ...EXTRAS[pick.accessory],
    ];
    return {pick, parts, view: VIEW};
  }

  /**
   * @param id - the stable key of() takes.
   * @returns the face colour of() picks for id; the hub paints a human's initials circle with it.
   */
  function colour(id) {
    return COLOURS[of(id).pick.colour];
  }

  return {SIZE, COUNTS, COMBINATIONS, of, hash, colour};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Faces;
}
