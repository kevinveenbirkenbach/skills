const Bubbles = (() => {
  "use strict";
  const SCALES = [1, 0.8, 0.65];
  const SMALLEST = 0.5;
  const PACE = 180;
  const SHORTEST = 1.5;
  const QUIET_SCALE = 0.8;
  const QUIET_WAIT = 30;
  const EDGE = 8;
  const TAIL = 10;
  const TAIL_INSET = 18;
  const ARC_FROM = 100;
  const ARC_TO = 260;

  function scale(position) {
    return SCALES[position] ?? SMALLEST;
  }

  function words(text) {
    return String(text || "").split(/\s+/).filter(Boolean);
  }

  function reading(count) {
    return Math.max(SHORTEST, (count * 60) / PACE);
  }

  function reveals(count, duration) {
    return Array.from({length: count}, (_, index) => (index / count) * duration);
  }

  function shown(count, duration, elapsed) {
    return reveals(count, duration).filter((at) => at <= elapsed).length;
  }

  function picked(row, speech) {
    return row.class === "mayday" || speech.classes.includes(row.class);
  }

  /**
   * @param {object|null} head the row that sounds or loads now.
   * @param {Array<object>} pending the rows of the speech queue, in order.
   * @param {Array<object>} [quiet] the silent bubbles on screen, rows that are not read aloud.
   * @returns {Array<object>} who, item and scale of one bubble per agent: the speech queue first, by its position, then the silent bubbles of agents the queue leaves free.
   */
  function plan(head, pending, quiet) {
    const queue = head ? [head, ...pending] : pending;
    const shift = head ? 0 : 1;
    const seen = new Set();
    const once = (item, size) => {
      if (seen.has(item.who)) {
        return [];
      }
      seen.add(item.who);
      return [{who: item.who, item, scale: size}];
    };
    return [...queue.flatMap((item, index) => once(item, scale(index + shift))), ...(quiet || []).flatMap((item) => once(item, QUIET_SCALE))];
  }

  /**
   * @param {Array<object>} showing the silent bubbles on screen now.
   * @param {Array<object>} waiting the silent bubbles that wait, oldest first.
   * @param {Set<string>} taken the agents a speech bubble shows now.
   * @returns {object} start: the oldest waiting bubble once it reaches the front, that is no speech row is queued and no silent bubble shows, else none; waiting: the rest, still waiting.
   */
  function admit(showing, waiting, taken) {
    if (showing.length || taken.size || !waiting.length) {
      return {start: [], waiting};
    }
    const [first, ...rest] = waiting;
    return {start: [first], waiting: rest};
  }

  /**
   * @param {Array<object>} waiting the silent bubbles that wait, oldest first.
   * @param {object} item the silent bubble of a row that arrived live.
   * @returns {Array<object>} the waiting bubbles with the item last, at most QUIET_WAIT, the oldest dropped first.
   */
  function queued(waiting, item) {
    return [...waiting, item].slice(-QUIET_WAIT);
  }

  function tenth(value) {
    return Math.round(value * 10) / 10 || 0;
  }

  function clamp(value, low, high) {
    return Math.max(low, Math.min(value, high));
  }

  /**
   * @param {number} count how many avatars circle the bubble icon.
   * @param {number} reach the ring's radius in px.
   * @returns {Array<object>} x and y in px from the ring's middle of each avatar, evenly spaced on the lower half ring
   * from ARC_FROM to ARC_TO degrees (0 straight above, clockwise), so no avatar passes over the icon in the middle.
   */
  function ring(count, reach) {
    return Array.from({length: count}, (_, index) => {
      const turn = ((ARC_FROM + ((index + 0.5) / count) * (ARC_TO - ARC_FROM)) * Math.PI) / 180;
      return {x: tenth(Math.sin(turn) * reach), y: tenth(-Math.cos(turn) * reach)};
    });
  }

  /**
   * @param {number} count how many avatars stand still under reduced motion.
   * @param {number} gap the px from one avatar's middle to the next.
   * @param {number} depth the px the row stands below the ring's middle, beside the front spot.
   * @returns {Array<object>} x and y in px from the ring's middle of each avatar, in one row leftwards of the front spot.
   */
  function row(count, gap, depth) {
    return Array.from({length: count}, (_, index) => ({x: -(index + 1) * gap, y: depth}));
  }

  /**
   * @param {object|null} icon the bubble icon's box: left, top, width, height.
   * @param {number} reach the px the avatars reach from the ring's middle.
   * @param {object} viewport the window's width and height.
   * @returns {object|null} x and y of the ring's middle: the icon's middle, moved sideways and up just enough to keep the
   * lower half ring inside the window, never below the icon; null while the icon is not drawn.
   */
  function orbit(icon, reach, viewport) {
    if (!icon || !(icon.width > 0 && icon.height > 0)) {
      return null;
    }
    return {
      x: clamp(icon.left + icon.width / 2, EDGE + reach, viewport.width - EDGE - reach),
      y: Math.min(icon.top + icon.height / 2, viewport.height - EDGE - reach),
    };
  }

  /**
   * @param {object|null} anchor the speaking avatar's box: left, top, width, height.
   * @param {object} size the bubble's width and height.
   * @param {object} viewport the window's width and height.
   * @returns {object|null} left and top of a bubble opening below the avatar, fully inside the window, and tail: the px
   * from the bubble's left edge to its tail, which points up at the avatar's middle; null without a drawn anchor or
   * when the bubble does not fit below it.
   */
  function place(anchor, size, viewport) {
    if (!anchor || !(anchor.width > 0 && anchor.height > 0)) {
      return null;
    }
    const middle = anchor.left + anchor.width / 2;
    const top = anchor.top + anchor.height + TAIL;
    if (top + size.height > viewport.height - EDGE) {
      return null;
    }
    const left = Math.max(EDGE, Math.min(middle - size.width / 2, viewport.width - EDGE - size.width));
    return {left: tenth(left), top: tenth(top), tail: tenth(clamp(middle - left, TAIL_INSET, Math.max(TAIL_INSET, size.width - TAIL_INSET)))};
  }

  return {SCALES, SMALLEST, PACE, SHORTEST, QUIET_SCALE, QUIET_WAIT, EDGE, TAIL, scale, words, reading, reveals, shown, picked, plan, admit, queued, ring, row, orbit, place};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Bubbles;
}
