const HarbourRegistry = (() => {
  "use strict";
  const KINDS = {
    layer: ["draw"],
    tween: ["at"],
    event: ["on", "run"],
    overlay: ["update"],
    sprites: ["sprites"],
    entities: ["entities"],
    paint: ["draw"],
  };
  const book = new Map(Object.keys(KINDS).map((kind) => [kind, []]));
  const failed = new Set();
  const told = {report: null};

  /**
   * @param {string} kind a key of KINDS: layer {id, depth, draw(ctx, frame)} paints after the sprites of its depth;
   * tween {id, at(sprite, nowMs)} returns {dx, dy, alpha} for a sprite in motion, with still true for one that asks for
   * no next frame, else null; event {id, on, run(payload)} hears the Harbour's events (emit()); overlay {id,
   * update(layer, frame)} owns DOM in the overlay layer, frame {cam, viewport, level, lit, scene}; sprites {id, sprites(model, scene,
   * input), sig(input)?} adds sprites, each bound to a real state id its sprites.json binds allow, to every scene
   * {model, piers, stations, entities}; entities {id, entities(model, scene, input), sig(input)?} adds entities {id,
   * kind, label, box, ...} the overlay, the filters, the search and the Tab walk take like the yard's own; input is
   * {state, harbour}, and sig(input) a JSON value whose change builds the scene again; paint {id, draw(ctx, box,
   * colors)} paints the sprites whose paint is its id.
   * @param {Object} entry the entry, with a unique id per kind and the members KINDS names; order (a number, 0 when
   * left out) sorts entries of one kind.
   * @returns {Function} removes the entry again.
   */
  function register(kind, entry) {
    if (!book.has(kind)) {
      throw new Error(`unknown harbour kind ${kind}`);
    }
    const missing = ["id", ...KINDS[kind]].filter((member) => entry[member] === undefined);
    if (missing.length) {
      throw new Error(`harbour ${kind} lacks ${missing.join(", ")}`);
    }
    const list = book.get(kind);
    if (list.some((other) => other.id === entry.id)) {
      throw new Error(`harbour ${kind} ${entry.id} is registered twice`);
    }
    list.push(entry);
    return () => {
      const at = list.indexOf(entry);
      if (at >= 0) {
        list.splice(at, 1);
      }
    };
  }

  /**
   * @param {string} kind a key of KINDS.
   * @returns {Object[]} its entries by order, then id.
   */
  const entries = (kind) => [...(book.get(kind) || [])].sort((a, b) => (a.order || 0) - (b.order || 0) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));

  /**
   * @param {Function} report (title, lines) => void: the page's error notice, told once per failing entry.
   */
  const onError = (report) => {
    told.report = report;
  };

  /**
   * @param {string} kind the entry's kind, or "scene" for the Harbour's own model and layout.
   * @param {Object} entry the entry called into ({id}).
   * @param {Function} call () => the one call into the entry.
   * @param {*} fallback what a call that throws yields.
   * @returns {*} call()'s result, else fallback; the error is told to onError()'s report once per kind and id, so a
   * broken entry costs neither the other entries nor the hub's render, and no notice repeats per frame.
   */
  function guard(kind, entry, call, fallback) {
    try {
      return call();
    } catch (error) {
      tell(kind, entry.id, error);
      return fallback;
    }
  }

  /**
   * @param {string} kind what failed, such as an entry's kind or "picture".
   * @param {string} id which one.
   * @param {*} error the error or message.
   * Tells onError()'s report once per kind and id.
   */
  function tell(kind, id, error) {
    const key = `${kind}:${id}`;
    if (!failed.has(key)) {
      failed.add(key);
      if (told.report) {
        told.report(`Harbour ${kind} ${id} failed`, [String((error && error.message) || error)]);
      }
    }
  }

  /**
   * @param {string} name the event: state ({state, harbour} on every redraw, before the scene signature check), scene,
   * camera, focus, filter, open ({entity, node} for an entity the page opens nothing for), tools ({tools}, the list
   * the Harbour's tool bar shows after its own tools, each entry pushing its elements) or close ({hidden}: hidden true
   * when the browser hid the tab, false when the operator left the Harbour).
   * @param {Object} payload what the event carries.
   * Runs every entry that hears it, each guarded, so one that throws leaves the others running.
   */
  function emit(name, payload) {
    entries("event").filter((entry) => entry.on === name).forEach((entry) => guard("event", entry, () => entry.run(payload), null));
  }

  return {register, entries, onError, guard, tell, emit};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourRegistry;
}
