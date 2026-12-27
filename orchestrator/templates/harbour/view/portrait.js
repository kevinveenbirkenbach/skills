const HarbourPortrait = (() => {
  "use strict";
  const NUMBER = /-?\d*\.?\d+(?:e[-+]?\d+)?/gi;
  const cache = new Map();
  const CACHE_LIMIT = 400;

  const num = (attrs, key, fallback = 0) => (Number.isFinite(Number(attrs[key])) && attrs[key] !== "" && attrs[key] !== undefined ? Number(attrs[key]) : fallback);

  /**
   * @param {string} tag an SVG element name of a Faces part.
   * @param {Object} attrs its attributes.
   * @returns {Path2D|null} its outline in the face's view box; null for an element without one.
   */
  function outline(tag, attrs) {
    const path = new Path2D();
    if (tag === "path" && attrs.d) {
      return new Path2D(attrs.d);
    }
    if (tag === "ellipse" || tag === "circle") {
      const [rx, ry] = tag === "circle" ? [num(attrs, "r"), num(attrs, "r")] : [num(attrs, "rx"), num(attrs, "ry")];
      path.ellipse(num(attrs, "cx"), num(attrs, "cy"), Math.max(0, rx), Math.max(0, ry), 0, 0, 2 * Math.PI);
      return path;
    }
    if (tag === "rect") {
      path.roundRect(num(attrs, "x"), num(attrs, "y"), num(attrs, "width"), num(attrs, "height"), num(attrs, "rx", num(attrs, "ry")));
      return path;
    }
    if (tag === "line") {
      path.moveTo(num(attrs, "x1"), num(attrs, "y1"));
      path.lineTo(num(attrs, "x2"), num(attrs, "y2"));
      return path;
    }
    if (tag === "polygon" || tag === "polyline") {
      const points = (String(attrs.points || "").match(NUMBER) || []).map(Number);
      for (let at = 0; at + 1 < points.length; at += 2) {
        path[at ? "lineTo" : "moveTo"](points[at], points[at + 1]);
      }
      if (tag === "polygon") {
        path.closePath();
      }
      return path;
    }
    return null;
  }

  /**
   * @param {string} id the agent's stable key, as Faces.of() takes it.
   * @returns {Object} {view: [x, y, w, h], parts: [{path, attrs}]} of its face, cached per id.
   */
  function shape(id) {
    if (!cache.has(id)) {
      if (cache.size >= CACHE_LIMIT) {
        cache.delete(cache.keys().next().value);
      }
      const made = Faces.of(id);
      const view = String(made.view).match(NUMBER).map(Number);
      cache.set(id, {view, parts: made.parts.map(([tag, attrs]) => ({path: outline(tag, attrs || {}), attrs: attrs || {}})).filter((part) => part.path)});
    }
    return cache.get(id);
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {string} id the agent's stable key.
   * @param {number} cx the face disc's centre x in canvas pixels.
   * @param {number} cy its centre y.
   * @param {number} r its radius.
   * @param {number} [alpha] the opacity of the whole face, below 1 for a sprite a filter dims.
   * Draws the face of Faces.of(id) into the disc, clipped round, its view box filling the disc: an agent's face only,
   * a human wears its avatar on the overlay instead (decision 5).
   */
  function draw(ctx, id, cx, cy, r, alpha = 1) {
    const {view, parts} = shape(id);
    const [vx, vy, vw, vh] = view;
    const k = (2 * r) / Math.max(vw, vh);
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, 2 * Math.PI);
    ctx.clip();
    ctx.translate(cx - (vx + vw / 2) * k, cy - (vy + vh / 2) * k);
    ctx.scale(k, k);
    for (const {path, attrs} of parts) {
      if (attrs.fill !== "none") {
        ctx.fillStyle = attrs.fill || "#000";
        ctx.globalAlpha = alpha * num(attrs, "opacity", 1) * num(attrs, "fill-opacity", 1);
        ctx.fill(path);
      }
      if (attrs.stroke && attrs.stroke !== "none") {
        ctx.strokeStyle = attrs.stroke;
        ctx.lineWidth = num(attrs, "stroke-width", 1);
        ctx.lineCap = attrs["stroke-linecap"] || "butt";
        ctx.lineJoin = attrs["stroke-linejoin"] || "miter";
        ctx.globalAlpha = alpha * num(attrs, "opacity", 1) * num(attrs, "stroke-opacity", 1);
        ctx.stroke(path);
      }
    }
    ctx.restore();
  }

  return {draw};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourPortrait;
}
