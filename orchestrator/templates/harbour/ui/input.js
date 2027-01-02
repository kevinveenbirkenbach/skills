const HarbourInput = (() => {
  "use strict";
  const WHEEL = 0.0015;
  const LINE = 16;
  const DRAG_PX = 4;
  const PAN_PX = 80;
  const MOVES = {
    in: ["zoom", HarbourCamera.STEP], out: ["zoom", 1 / HarbourCamera.STEP], fit: ["fit"],
    left: ["pan", PAN_PX, 0], right: ["pan", -PAN_PX, 0], up: ["pan", 0, PAN_PX], down: ["pan", 0, -PAN_PX],
    "replay-back": ["step", -1], "replay-on": ["step", 1], "replay-live": ["live"],
  };
  const SCOPE = "harbour";
  const KIND = "stage";
  const TYPING = "input, select, textarea, [contenteditable]";

  /**
   * @param {number} deltaY a wheel event's deltaY.
   * @param {number} mode its deltaMode: 0 pixels, 1 lines.
   * @returns {number} the zoom factor of the turn, above 1 closer: a smooth exponential step, a line counting LINE
   * pixels.
   */
  const factorOf = (deltaY, mode) => Math.exp(-deltaY * (mode === 1 ? LINE : 1) * WHEEL);

  /**
   * @param {KeyboardEvent} event a keydown.
   * @returns {Array|null} the MOVES entry of the stage key it presses, [op, ...arguments]: the move of the Harbour's
   * entry of kind stage in Shortcuts.TABLE, the operator's own binding included, whose key is the event's chord; null
   * for a modified key, a key typed into a field, or a chord no stage entry takes.
   */
  function keyOf(event) {
    if (event.ctrlKey || event.metaKey || event.altKey || (event.target && event.target.closest && event.target.closest(TYPING))) {
      return null;
    }
    const move = Shortcuts.moves(SCOPE, KIND)[Shortcuts.chordOf(event)];
    return move ? MOVES[move] : null;
  }

  /**
   * @param {Element} stage the element holding canvas and overlay.
   * @param {Object} ops {pan(dx, dy), zoom(factor, x, y), jump(x, y, up), fit(), step(minutes), live()}: x and y in CSS pixels from the stage's
   * top left corner.
   * @returns {Function} detaches every listener again. One pointer drags the view, two pinch it, the wheel zooms about
   * the pointer, a double-click jumps one level in (with Shift one out), the stage keys (keyOf()) do the same from the
   * keyboard; a press that dragged swallows its own click, so a pan never opens a spot, and every click ends the drag,
   * so a pinch, which ends without a click, never swallows the next keyboard click (detail 0).
   */
  function attach(stage, ops) {
    const pointers = new Map();
    const at = (event) => {
      const box = stage.getBoundingClientRect();
      return [event.clientX - box.left, event.clientY - box.top];
    };
    let travelled = 0;
    let pinch = null;
    const spread = () => {
      const [a, b] = [...pointers.values()];
      return {d: Math.hypot(a[0] - b[0], a[1] - b[1]), x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2};
    };
    const handlers = {
      pointerdown(event) {
        pointers.set(event.pointerId, at(event));
        travelled = pointers.size === 1 ? 0 : travelled;
        pinch = pointers.size === 2 ? spread() : null;
      },
      pointermove(event) {
        if (!pointers.has(event.pointerId)) {
          return;
        }
        const [x, y] = at(event);
        const [px, py] = pointers.get(event.pointerId);
        pointers.set(event.pointerId, [x, y]);
        if (pointers.size === 2 && pinch) {
          const next = spread();
          if (pinch.d > 0 && next.d > 0) {
            ops.zoom(next.d / pinch.d, next.x, next.y);
          }
          pinch = next;
          travelled = DRAG_PX + 1;
          return;
        }
        travelled += Math.hypot(x - px, y - py);
        if (travelled > DRAG_PX) {
          if (!stage.hasPointerCapture(event.pointerId)) {
            stage.setPointerCapture(event.pointerId);
          }
          ops.pan(x - px, y - py);
        }
      },
      pointerup(event) {
        pointers.delete(event.pointerId);
        pinch = null;
      },
      pointercancel(event) {
        pointers.delete(event.pointerId);
        pinch = null;
      },
      click(event) {
        const dragged = event.detail > 0 && travelled > DRAG_PX;
        travelled = 0;
        if (dragged) {
          event.stopPropagation();
          event.preventDefault();
        }
      },
      wheel(event) {
        event.preventDefault();
        const [x, y] = at(event);
        ops.zoom(factorOf(event.deltaY, event.deltaMode), x, y);
      },
      dblclick(event) {
        event.preventDefault();
        const [x, y] = at(event);
        ops.jump(x, y, event.shiftKey);
      },
      keydown(event) {
        const found = keyOf(event);
        if (!found) {
          return;
        }
        event.preventDefault();
        event.stopPropagation();
        const [op, ...args] = found;
        const box = stage.getBoundingClientRect();
        if (op === "zoom") {
          ops.zoom(args[0], box.width / 2, box.height / 2);
        } else if (op === "pan") {
          ops.pan(args[0], args[1]);
        } else {
          ops[op](...args);
        }
      },
    };
    const options = (name) => (name === "click" ? {capture: true} : name === "wheel" ? {passive: false} : {});
    Object.entries(handlers).forEach(([name, run]) => stage.addEventListener(name, run, options(name)));
    return () => Object.entries(handlers).forEach(([name, run]) => stage.removeEventListener(name, run, options(name)));
  }

  return {TYPING, factorOf, attach};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourInput;
}
