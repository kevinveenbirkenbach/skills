const HarbourOverlay = (() => {
  "use strict";
  const RANK = ["station", "railway", "pier", "boat", "operator", "person", "worker", "bench", "apprentice", "guest", "crate", "boom", "review"];
  const MIN_PX = 18;
  const SPOT = "harbour-spot";
  const WORDS = "harbour-tag-text";
  const STAYING = ":not([data-vanishing])";

  const mark = (node, name, value) => {
    if (node.getAttribute(name) !== value) {
      node.setAttribute(name, value);
    }
  };

  /**
   * @param {Object[]} entities the scene's entities.
   * @returns {Object[]} them in the order Tab walks them: stations, the crane queue, piers, boats, the operator, people,
   * workers, benches, apprentices, guests, crates, booms, review runs, the rest; within a kind left to right, then top to bottom,
   * then by id; an entity whose owner names another entity right after that one.
   */
  function order(entities) {
    const byId = new Map(entities.map((entity) => [entity.id, entity]));
    const rank = (entity) => {
      const at = RANK.indexOf(entity.kind);
      return at < 0 ? RANK.length : at;
    };
    const ownerOf = (entity) => (typeof entity.owner === "string" && byId.get(entity.owner)) || entity;
    const compare = (a, b) => rank(a) - rank(b) || a.box.x - b.box.x || a.box.y - b.box.y || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
    return [...entities].sort((a, b) => compare(ownerOf(a), ownerOf(b)) || compare(a, b));
  }

  /**
   * @param {Object} entity a scene entity.
   * @param {Object} cam the camera {x, y, scale}.
   * @param {Object} viewport {w, h}.
   * @returns {Object} the spot's screen box {x, y, w, h}: the entity's box on screen, grown about its centre to at least
   * MIN_PX on each side so a focused spot stays visible.
   */
  function spotBox(entity, cam, viewport) {
    const [x, y] = HarbourCamera.toScreen(cam, viewport, entity.box.x, entity.box.y);
    const [w, h] = [entity.box.w * cam.scale, entity.box.h * cam.scale];
    const [sw, sh] = [Math.max(MIN_PX, w), Math.max(MIN_PX, h)];
    return {x: x - (sw - w) / 2, y: y - (sh - h) / 2, w: sw, h: sh};
  }

  /**
   * @param {Object} box a spot's screen box {x, y, w, h} (spotBox()).
   * @param {Object} viewport the stage {w, h}.
   * @returns {Object} the room the spot's label pill has inside the stage, in px: left and right from the spot's centre
   * to the stage's sides, top from the spot's top to the stage's top, none below 0; the style clamps the pill, centred
   * above the spot, into that room, so no pill pokes past the stage edge.
   */
  function tagRoom(box, viewport) {
    const centre = box.x + box.w / 2;
    return {left: Math.max(0, centre), right: Math.max(0, viewport.w - centre), top: Math.max(0, box.y)};
  }

  function spot(doc, entity) {
    const node = doc.createElement("button");
    node.type = "button";
    node.className = SPOT;
    node.dataset.entity = entity.id;
    const tag = doc.createElement("span");
    tag.className = "harbour-tag";
    const words = doc.createElement("span");
    words.className = WORDS;
    tag.append(words);
    node.append(tag);
    return node;
  }

  function label(node, entity) {
    const said = [entity.label, entity.note].filter(Boolean).join(" · ");
    mark(node, "data-problem", String(entity.problem));
    mark(node, "aria-label", said);
    mark(node, "data-tip", said);
    const words = node.firstElementChild.lastElementChild;
    if (words.textContent !== said) {
      words.textContent = said;
    }
  }

  /**
   * @param {Map} spots sync()'s map.
   * @param {Object[]} entities the scene's entities.
   * @param {Function} decorate (entity) => a node shown before the label, such as a human's ringed avatar, or null.
   * @param {Function} drop (node) => void: takes a decoration out of the page, the page's vanish().
   * Puts decorate()'s node before each spot's label, swaps it when its markup changed and lets it leave through drop()
   * when decorate() gives none; a tag whose decoration stays is not touched.
   */
  function dress(spots, entities, decorate, drop) {
    for (const entity of entities) {
      const node = spots.get(entity.id);
      if (!node) {
        continue;
      }
      const tag = node.firstElementChild;
      const words = tag.lastElementChild;
      const worn = words.previousElementSibling;
      const extra = decorate(entity);
      if (!extra) {
        if (worn) {
          drop(worn);
        }
      } else if (!worn || worn.outerHTML !== extra.outerHTML) {
        tag.replaceChildren(extra, words);
      }
    }
  }

  /**
   * @param {Element} layer the overlay layer over the canvas.
   * @param {Object[]} entities the scene's entities.
   * @param {Function} drop (node) => void: takes a spot out of the page, the page's vanish(), which fades it and marks
   * it data-vanishing meanwhile.
   * @returns {Map} entity id to its spot: one focusable button per entity in order() of the walk, labelled, its
   * decoration left to dress(); spots of gone entities leave through drop(), inert at once, the rest keep their node
   * and the focused one its focus; the spots stand ahead of every other child of the layer that is not aria-hidden,
   * so Tab from the stage reaches them first.
   */
  function sync(layer, entities, drop) {
    const kept = new Map([...layer.querySelectorAll(`:scope > .${SPOT}${STAYING}`)].map((node) => [node.dataset.entity, node]));
    const walk = order(entities);
    const wanted = new Set(walk.map((entity) => entity.id));
    kept.forEach((node, id) => {
      if (!wanted.has(id)) {
        node.inert = true;
        drop(node);
        kept.delete(id);
      }
    });
    walk.forEach((entity) => {
      if (!kept.has(entity.id)) {
        kept.set(entity.id, spot(layer.ownerDocument, entity));
      }
      label(kept.get(entity.id), entity);
    });
    const current = [...layer.querySelectorAll(`:scope > .${SPOT}${STAYING}`)].map((node) => node.dataset.entity);
    if (current.join("\n") !== walk.map((entity) => entity.id).join("\n")) {
      const focused = layer.ownerDocument.activeElement;
      const nodes = walk.map((entity) => kept.get(entity.id));
      const after = [...layer.querySelectorAll(":scope > *")].find((node) => !node.classList.contains(SPOT) && node.getAttribute("aria-hidden") !== "true");
      if (after) {
        after.before(...nodes);
      } else {
        layer.append(...nodes);
      }
      if (focused && focused.isConnected && focused !== layer.ownerDocument.activeElement) {
        focused.focus({preventScroll: true});
      }
    }
    return new Map(walk.map((entity) => [entity.id, kept.get(entity.id)]));
  }

  /**
   * @param {Map} spots sync()'s map.
   * @param {Object[]} entities the scene's entities.
   * @param {Object} frame {cam, viewport, level, lit}: lit as HarbourFilters.lit() gives it.
   * Moves every spot over its entity and marks it, each mark written only when it changes: data-shown while the level
   * draws its sprite, data-tagged while the level shows its label, data-lit false for a spot a filter dims; its label's
   * room (tagRoom()) as --tag-left, --tag-right and --tag-top.
   */
  function place(spots, entities, frame) {
    for (const entity of entities) {
      const node = spots.get(entity.id);
      if (!node) {
        continue;
      }
      const box = spotBox(entity, frame.cam, frame.viewport);
      node.style.transform = `translate(${box.x.toFixed(1)}px, ${box.y.toFixed(1)}px)`;
      node.style.width = `${box.w.toFixed(1)}px`;
      node.style.height = `${box.h.toFixed(1)}px`;
      const room = tagRoom(box, frame.viewport);
      ["left", "right", "top"].forEach((side) => node.style.setProperty(`--tag-${side}`, `${room[side].toFixed(1)}px`));
      mark(node, "data-shown", String(entity.level <= frame.level));
      mark(node, "data-tagged", String(entity.tag <= frame.level));
      mark(node, "data-lit", String(!frame.lit || frame.lit.has(entity.id)));
    }
  }

  return {spotBox, tagRoom, sync, dress, place};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourOverlay;
}
