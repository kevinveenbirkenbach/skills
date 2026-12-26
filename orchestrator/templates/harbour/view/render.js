const HarbourRender = (() => {
  "use strict";
  const DIM = 0.22;
  const GROUND_DIM = 0.5;
  const GLOW = 1.6;

  const PAINTS = {
    ball(ctx, box, colors) {
      ctx.fillStyle = colors.bad;
      ctx.beginPath();
      ctx.arc(box.x + box.w / 2, box.y + box.h / 2, Math.min(box.w, box.h) / 2, 0, 2 * Math.PI);
      ctx.fill();
    },
    lamp(ctx, box, colors) {
      const [cx, cy, r] = [box.x + box.w / 2, box.y + box.h / 2, (GLOW * Math.min(box.w, box.h)) / 2];
      const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, r);
      glow.addColorStop(0, colors.bad);
      glow.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = glow;
      ctx.fillRect(cx - r, cy - r, 2 * r, 2 * r);
    },
  };

  /**
   * @param {Object} sprite a scene sprite.
   * @param {Object[]} tweens HarbourRegistry tween entries.
   * @param {number} now epoch milliseconds.
   * @returns {Object} {dx, dy, skew, alpha, moving}: the sum of the offsets and skews every tween gives the sprite now,
   * the product of their alphas, and whether any tween moves it; a step marked still (such as a hidden prop) asks for
   * no next frame.
   */
  function motion(sprite, tweens, now) {
    const found = {dx: 0, dy: 0, skew: 0, alpha: 1, moving: false};
    for (const tween of tweens) {
      const step = HarbourRegistry.guard("tween", tween, () => tween.at(sprite, now), null);
      if (step) {
        found.dx += step.dx || 0;
        found.dy += step.dy || 0;
        found.skew += step.skew || 0;
        found.alpha *= step.alpha === undefined ? 1 : step.alpha;
        found.moving = found.moving || step.still !== true;
      }
    }
    return found;
  }

  /**
   * @param {number} skew a tween's lean.
   * @param {number} foot the screen y of the picture's foot.
   * @returns {number[]} the canvas transform [a, b, c, d, e, f] that leans a picture about its foot: a point h pixels
   * above the foot moves skew × h to the side.
   */
  const leaning = (skew, foot) => [1, 0, -skew, 1, skew * foot, 0];

  /**
   * @param {number} skew a tween's lean.
   * @param {number} foot the screen y of the picture's foot.
   * @param {number} x the screen x of a point of the upright picture.
   * @param {number} y its screen y.
   * @returns {number[]} [x, y] where leaning() puts that point.
   */
  function leaned(skew, foot, x, y) {
    const [a, b, c, d, e, f] = leaning(skew, foot);
    return [a * x + c * y + e, b * x + d * y + f];
  }

  /**
   * @param {Object} frame {ctx, cam, viewport {w, h}, dpr, level, table, sprites, image(key), lit, colors {bg, bad},
   * now}: lit the Set of entity ids a filter leaves lit, null without a filter; image(key, haze) the loaded picture of a
   * HarbourAtlas key, faded by the sprite's haze (0 when it has none), or null.
   * @returns {Object} {drawn, moving, rect}: how many sprites it painted, whether a tween still moves one, and the world
   * rectangle shown. Paints depth by depth, back to front, every registered layer after the sprites of its depth with
   * the frame plus rect and seen, the pictures painted so far {sprite, entry, box, alpha, skew}, box in screen pixels
   * before the skew; a sprite a tween hides (alpha 0), outside the view, too fine for the level, with its tile still
   * loading, with a name sprites.json lacks or a paint neither PAINTS nor a registered paint entry knows is skipped,
   * its picture never asked of image(). A strip that tiles overlaps its neighbour by a pixel; a tween's skew leans the
   * picture about its foot (leaning()). Every registered tween, layer and paint is guarded, a layer inside its own
   * saved context.
   */
  function draw(frame) {
    const {ctx, cam, viewport, dpr, table} = frame;
    const index = new Map(table.sprites.map((entry) => [entry.name, entry]));
    const rect = HarbourCamera.view(cam, viewport);
    const tweens = HarbourRegistry.entries("tween");
    const layers = HarbourRegistry.entries("layer");
    const paints = new Map(HarbourRegistry.entries("paint").map((entry) => [entry.id, (box) => HarbourRegistry.guard("paint", entry, () => entry.draw(ctx, box, frame.colors), null)]));
    Object.entries(PAINTS).forEach(([kind, paint]) => paints.set(kind, (box) => paint(ctx, box, frame.colors)));
    const depths = [...new Set([...frame.sprites.map((sprite) => sprite.depth), ...layers.map((layer) => layer.depth)])].sort((a, b) => a - b);
    const screen = (box) => {
      const [x, y] = HarbourCamera.toScreen(cam, viewport, box.x, box.y);
      return {x, y, w: box.w * cam.scale, h: box.h * cam.scale};
    };
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalAlpha = 1;
    ctx.fillStyle = frame.colors.bg;
    ctx.fillRect(0, 0, viewport.w, viewport.h);
    let drawn = 0;
    let moving = false;
    const seen = [];
    for (const depth of depths) {
      for (const sprite of frame.sprites.filter((one) => one.depth === depth)) {
        const move = motion(sprite, tweens, frame.now);
        moving = moving || move.moving;
        const box = {x: sprite.x + move.dx, y: sprite.y + move.dy, w: sprite.w, h: sprite.h};
        if (move.alpha <= 0 || !HarbourCamera.meets(box, rect)) {
          continue;
        }
        const lit = !frame.lit ? 1 : sprite.entity ? (frame.lit.has(sprite.entity) ? 1 : DIM) : GROUND_DIM;
        const alpha = lit * move.alpha;
        const shown = screen(box);
        ctx.globalAlpha = alpha;
        if (sprite.paint) {
          if (paints.has(sprite.paint)) {
            paints.get(sprite.paint)(shown);
            drawn += 1;
          }
          continue;
        }
        const entry = index.get(sprite.sprite);
        if (!entry) {
          continue;
        }
        const level = HarbourAtlas.levelFor(entry, frame.level, table.levels);
        const image = level ? frame.image(`${level}/${sprite.sprite}`, sprite.haze || 0) : null;
        if (!image) {
          continue;
        }
        if (move.skew) {
          ctx.save();
          ctx.transform(...leaning(move.skew, shown.y + shown.h));
        }
        ctx.drawImage(image, shown.x, shown.y, shown.w + (entry.tile ? 1 : 0), shown.h);
        drawn += 1;
        seen.push({sprite, entry, box: shown, alpha, skew: move.skew});
        if (sprite.face && entry.face) {
          const [fx, fy, fr] = entry.face;
          HarbourPortrait.draw(ctx, sprite.face, shown.x + fx * shown.w, shown.y + fy * shown.h, fr * Math.min(shown.w, shown.h), alpha);
        }
        if (move.skew) {
          ctx.restore();
        }
      }
      ctx.globalAlpha = 1;
      layers.filter((layer) => layer.depth === depth).forEach((layer) => {
        ctx.save();
        HarbourRegistry.guard("layer", layer, () => layer.draw(ctx, {...frame, rect, seen}), null);
        ctx.restore();
      });
    }
    ctx.globalAlpha = 1;
    return {drawn, moving, rect};
  }

  return {DIM, GROUND_DIM, leaned, draw};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourRender;
}
