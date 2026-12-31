const HarbourBrush = (() => {
  "use strict";
  const ICON_BOX = 16;
  const DOT_PX = 3.5;
  const DISC_PX = [7, 13];
  const WAVE_PX = [40, 220];
  const GLOW_PX = [18, 90];
  const FLAG_PX = [6, 12];
  const RINGS = 3;
  const TONE_VARS = {neutral: "--muted"};
  const glyphs = new Map();

  /**
   * @param {Document} doc the page, whose icon sheet holds the Bootstrap symbols the page uses.
   * @param {string} name an icon such as bi-envelope.
   * @returns {Path2D|null} the icon's outline in its 16 by 16 box, null while the sheet lacks it.
   */
  function glyph(doc, name) {
    if (!glyphs.has(name)) {
      const symbol = name ? doc.getElementById(name) : null;
      const paths = symbol ? [...symbol.querySelectorAll("path")] : [];
      const outline = paths.length ? new Path2D() : null;
      paths.forEach((path) => outline.addPath(new Path2D(path.getAttribute("d") || "")));
      glyphs.set(name, outline);
    }
    return glyphs.get(name);
  }

  /**
   * @param {Document} doc the page.
   * @returns {Function} (tone) => the CSS colour of a pill tone in the current theme, read once per tone.
   */
  function colours(doc) {
    const css = getComputedStyle(doc.documentElement);
    const found = new Map();
    return (tone) => {
      if (!found.has(tone)) {
        found.set(tone, css.getPropertyValue(TONE_VARS[tone] || `--${tone}`).trim() || css.getPropertyValue("--text").trim() || "#999");
      }
      return found.get(tone);
    };
  }

  const size = (range, level) => range[0] + ((range[1] - range[0]) * Math.min(level, 3)) / 3;

  function disc(ctx, x, y, r, fill, edge) {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.fillStyle = fill;
    ctx.fill();
    if (edge) {
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = edge;
      ctx.stroke();
    }
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} box the mark's box in screen pixels.
   * @param {string} ink the colour of the sign.
   * @param {number} px how high the sign is.
   * @param {string} sign the one character it writes into the middle of the box.
   */
  function letter(ctx, box, ink, px, sign) {
    ctx.fillStyle = ink;
    ctx.font = `bold ${Math.max(1, Math.round(px))}px sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(sign, box.x + box.w / 2, box.y + box.h / 2);
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} box the mark's box in screen pixels.
   * @param {string} fill the colour of the disc.
   * @param {string} ink the colour of its edge and of the sign.
   * @param {string} sign the one character in its middle.
   * Paints a disc with a sign, as large as the box lets it.
   */
  function badge(ctx, box, fill, ink, sign) {
    const [x, y, r] = [box.x + box.w / 2, box.y + box.h / 2, Math.min(box.w, box.h) / 2];
    ctx.save();
    ctx.beginPath();
    ctx.arc(x, y, r, 0, 2 * Math.PI);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.lineWidth = Math.max(1, r / 6);
    ctx.strokeStyle = ink;
    ctx.stroke();
    letter(ctx, box, ink, r * 1.3, sign);
    ctx.restore();
  }

  function glow(ctx, x, y, r, colour, alpha) {
    const shade = ctx.createRadialGradient(x, y, 0, x, y, r);
    shade.addColorStop(0, colour);
    shade.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.globalAlpha = alpha;
    ctx.fillStyle = shade;
    ctx.fillRect(x - r, y - r, 2 * r, 2 * r);
    ctx.globalAlpha = 1;
  }

  function icon(ctx, doc, name, x, y, r, colour, paper) {
    disc(ctx, x, y, r, paper, colour);
    const outline = glyph(doc, name);
    if (!outline) {
      disc(ctx, x, y, r * 0.45, colour);
      return;
    }
    const k = (1.2 * r) / ICON_BOX;
    ctx.save();
    ctx.translate(x - (ICON_BOX * k) / 2, y - (ICON_BOX * k) / 2);
    ctx.scale(k, k);
    ctx.fillStyle = colour;
    ctx.fill(outline);
    ctx.restore();
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context, in CSS pixels.
   * @param {Object} item a HarbourCarriers item.
   * @param {Object} paint {doc, point(x, y), level, colour(tone), paper, detail}: point maps world to screen.
   */
  function carrier(ctx, item, paint) {
    const [x, y] = paint.point(item.x, item.y);
    const colour = paint.colour(item.tone);
    const p = item.p;
    if (item.line && paint.detail > 1) {
      const [a, b] = [paint.point(item.line[0].x, item.line[0].y), paint.point(item.line[1].x, item.line[1].y)];
      ctx.globalAlpha = 0.35 + 0.4 * Math.abs(Math.sin(p * Math.PI * 6));
      ctx.strokeStyle = colour;
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.beginPath();
      ctx.moveTo(...a);
      ctx.lineTo(...b);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.globalAlpha = 1;
    }
    if (item.carrier === "waves" && paint.detail > 1) {
      for (let ring = 0; ring < RINGS; ring += 1) {
        const share = (p + ring / RINGS) % 1;
        ctx.globalAlpha = 1 - share;
        ctx.strokeStyle = colour;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(x, y, size(WAVE_PX, paint.level) * share, Math.PI * 0.95, Math.PI * 2.05);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      return;
    }
    if (["flash", "beacon", "siren"].includes(item.carrier)) {
      const tone = item.carrier === "flash" ? (Math.floor(p * 12) % 2 ? "info" : "bad") : item.tone;
      glow(ctx, x, y, size(GLOW_PX, paint.level), paint.colour(tone), 0.45 + 0.45 * Math.abs(Math.sin(p * Math.PI * 8)));
      return;
    }
    if (paint.level === 0 || paint.detail < 2 || ["blink", "look", "stamp"].includes(item.carrier)) {
      const fade = item.carrier === "blink" ? Math.abs(Math.sin(p * Math.PI * 4)) : 1;
      ctx.globalAlpha = fade;
      disc(ctx, x, y, item.carrier === "stamp" ? DOT_PX * 2 : DOT_PX, colour);
      ctx.globalAlpha = 1;
      return;
    }
    icon(ctx, paint.doc, item.icon, x, y, size(DISC_PX, paint.level), colour, paint.paper);
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} item a HarbourCarriers item; its flight or lit line draws as a still line that fades while its time
   * runs out, an item with neither draws nothing.
   * @param {Object} paint as for carrier().
   */
  function trail(ctx, item, paint) {
    const ends = item.trail || item.line;
    if (!ends) {
      return;
    }
    const [a, b] = [paint.point(ends[0].x, ends[0].y), paint.point(ends[1].x, ends[1].y)];
    ctx.globalAlpha = 0.6 * (1 - item.p);
    ctx.strokeStyle = paint.colour(item.tone);
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(...a);
    ctx.lineTo(...b);
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} box a mailbox's world box, whose raised flag is a pennant on a short pole at its right edge.
   * @param {Object} paint as for carrier(), with the tone of a post as tone.
   */
  function flag(ctx, box, paint) {
    const [x, y] = paint.point(box.x + box.w, box.y);
    const px = size(FLAG_PX, paint.level);
    ctx.strokeStyle = paint.colour("neutral");
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(x, y + px);
    ctx.lineTo(x, y - px);
    ctx.stroke();
    ctx.fillStyle = paint.colour(paint.tone);
    ctx.beginPath();
    ctx.moveTo(x, y - px);
    ctx.lineTo(x + px, y - px / 2);
    ctx.lineTo(x, y);
    ctx.closePath();
    ctx.fill();
  }

  /**
   * @param {CanvasRenderingContext2D} ctx the scene's context.
   * @param {Object} box the sailing ship's world box, already moved along its course.
   * @param {string} version the tag's version, hoisted as a flag above the ship's mast.
   * @param {Object} paint as for carrier(), with alpha the ship's.
   */
  function sign(ctx, box, version, paint) {
    const [x, y] = paint.point(box.x + box.w / 2, box.y);
    const px = size(FLAG_PX, paint.level);
    ctx.globalAlpha = paint.alpha;
    ctx.font = `600 ${Math.round(px * 1.2)}px system-ui, sans-serif`;
    const width = ctx.measureText(version).width + px;
    ctx.fillStyle = paint.colour("ok");
    ctx.fillRect(x, y - 2.2 * px, width, 1.8 * px);
    ctx.fillStyle = paint.paper;
    ctx.textBaseline = "middle";
    ctx.fillText(version, x + px / 2, y - 1.3 * px);
    ctx.globalAlpha = 1;
  }

  return {glyph, colours, disc, letter, badge, carrier, trail, flag, sign};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourBrush;
}
