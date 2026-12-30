const Keymap = (() => {
  "use strict";
  const PAD = "pad:";
  const PAD_BUTTONS = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "Back", "Start", "LS", "RS", "Up", "Down", "Left", "Right", "Home"];
  const PAD_STICKS = [["L", 0, 1], ["R", 2, 3]];
  const PAD_TOKEN = /^pad:[A-Za-z0-9-]{1,16}$/;
  const DEAD_ZONE = 0.5;
  const TRIGGER = 0.5;
  const ACTION_ID = /[^a-z0-9-]+/g;
  const leadOf = (key) => key.split(" ")[0];
  const same = (one, other) => one.length === other.length && one.every((key, index) => key === other[index]);
  const isPad = (key) => String(key).startsWith(PAD);

  /**
   * @param {Array<Array>} tabs Nav.TABS: [id, label] per top tab.
   * @param {Function} subViewsOf Nav.subViews of requirement 253: a tab id to its sub-views, each {id, label, icon, route}.
   * @param {Array<object>} table the shortcut table, Shortcuts.TABLE.
   * @returns {Array<object>} one general action per tab the table opens with no entry of its own (id go-<tab>, go
   * [tab, null]) and one per sub-view (id view-<tab>-<sub>, route the sub-view's hash) but a pane the table opens
   * already, such as Match, all without a default key.
   */
  function views(tabs, subViewsOf, table) {
    const opened = new Set(table.filter((item) => item.go && item.go[1] === null).map((item) => item.go[0]));
    const ids = new Set(table.map((item) => item.id));
    const panes = new Set(tabs.map(([tab]) => tab));
    const found = [];
    const add = (action) => {
      if (!ids.has(action.id)) {
        ids.add(action.id);
        found.push(action);
      }
    };
    for (const [tab, label] of tabs) {
      if (!opened.has(tab)) {
        add({id: `go-${tab}`, page: "general", keys: [], label: `Go to ${label}`, go: [tab, null]});
      }
      for (const sub of (subViewsOf(tab) || []).filter((one) => panes.has(one.screen) || !opened.has(one.screen))) {
        add({id: `view-${tab}-${String(sub.id).toLowerCase().replace(ACTION_ID, "-")}`, page: "general", keys: [], label: `Go to ${label} › ${sub.label}`, route: sub.route});
      }
    }
    return found;
  }

  /**
   * @param {Array<object>} actions the table with views() appended.
   * @param {object} keys keys.bindings of the view store: action id to the whole list of its key bindings.
   * @param {object} pads this browser's gamepad bindings: action id to its pad buttons.
   * @returns {Array<object>} the actions with their bindings: an action's stored list replaces its default keys, its
   * pad buttons follow them; ids the actions lack are left out.
   */
  function effective(actions, keys, pads) {
    return actions.map((item) => {
      const own = Object.hasOwn(keys, item.id) ? keys[item.id] : item.keys;
      const pad = Object.hasOwn(pads, item.id) ? pads[item.id] : [];
      return own === item.keys && !pad.length ? item : {...item, keys: [...own, ...pad]};
    });
  }

  /**
   * @param {Array<object>} table the effective actions.
   * @param {Array<Array>} scopes Shortcuts.SCOPES: [id, title, isPage].
   * @param {string} id the action that wants the key.
   * @param {string} key a chord, a sequence or a pad button.
   * @returns {object|null} the other action that already answers the key where this one does, else null: the same
   * scope, a page scope and the general one, and a single chord that leads a sequence there, or the other way round.
   */
  function holder(table, scopes, id, key) {
    const pages = new Set(scopes.filter(([, , isPage]) => isPage).map(([scope]) => scope));
    const own = table.find((item) => item.id === id);
    if (!own) {
      return null;
    }
    const meets = (scope) => scope === own.page || (scope === "general" && pages.has(own.page)) || (own.page === "general" && pages.has(scope));
    const hits = (keys) => keys.includes(key) || keys.some((other) => other.includes(" ") && leadOf(other) === key) || (key.includes(" ") && keys.includes(leadOf(key)));
    return table.find((item) => item.id !== id && meets(item.page) && hits(item.keys)) || null;
  }

  /**
   * @param {object} store the bindings of one kind: keys.bindings or the pad bindings.
   * @param {object} base action id to its default list of that kind: the table's keys, nothing for pads.
   * @param {string} id the action.
   * @param {string} key the binding to add.
   * @returns {object} the store with the key appended to the action's list, without any clash check.
   */
  function bind(store, base, id, key) {
    const list = Object.hasOwn(store, id) ? store[id] : base[id] || [];
    return {...store, [id]: [...list.filter((one) => one !== key), key]};
  }

  /**
   * @param {object} store the bindings of one kind.
   * @param {object} base action id to its default list of that kind.
   * @param {string} id the action.
   * @param {string} key the binding to drop.
   * @returns {object} the store without the key on that action; a list back at its default leaves the store.
   */
  function unbind(store, base, id, key) {
    const list = (Object.hasOwn(store, id) ? store[id] : base[id] || []).filter((one) => one !== key);
    const kept = {...store};
    delete kept[id];
    return same(list, base[id] || []) ? kept : {...kept, [id]: list};
  }

  /**
   * @param {object} store the bindings of one kind.
   * @param {string} id the action whose own bindings go.
   * @returns {object} the store without the action: its default keys again.
   */
  function reset(store, id) {
    const kept = {...store};
    delete kept[id];
    return kept;
  }

  /**
   * @param {Array<object>} table the effective actions.
   * @param {Array<Array>} scopes Shortcuts.SCOPES.
   * @param {object} store the bindings of the key's kind.
   * @param {object} base action id to its default list of that kind.
   * @param {string} id the action.
   * @param {string} key the binding the operator recorded.
   * @returns {object} {store, holder}: the store with the key bound, or the store unchanged and the action that holds
   * the key (requirement 254: no silent clash).
   */
  function add(table, scopes, store, base, id, key) {
    const own = table.find((item) => item.id === id);
    if (!own || own.keys.includes(key)) {
      return {store, holder: null};
    }
    const found = holder(table, scopes, id, key);
    return found ? {store, holder: found} : {store: bind(store, base, id, key), holder: null};
  }

  /**
   * @param {object} store the bindings of the key's kind.
   * @param {object} base action id to its default list of that kind.
   * @param {string} from the action that holds the key.
   * @param {string} to the action the operator moves it to.
   * @param {string} key the binding.
   * @returns {object} the store with the key taken from one action and given to the other.
   */
  function move(store, base, from, to, key) {
    return bind(unbind(store, base, from, key), base, to, key);
  }

  /**
   * @param {object} value what this browser kept as its pad bindings.
   * @returns {object} its well-formed part: action ids to lists of pad buttons.
   */
  function padStore(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      return {};
    }
    return Object.fromEntries(Object.entries(value).filter(([, keys]) => Array.isArray(keys)).map(([id, keys]) => [id, [...new Set(keys.filter((key) => typeof key === "string" && PAD_TOKEN.test(key)))]]).filter(([, keys]) => keys.length));
  }

  /**
   * @param {object} pad a Gamepad of navigator.getGamepads().
   * @returns {Array<string>} the buttons held now as pad bindings: the standard mapping's names (A, B, X, Y, LB, RB,
   * LT, RT, Back, Start, LS, RS, the D-pad Up, Down, Left, Right, Home) and each stick past DEAD_ZONE as one of four
   * directions (L-Up, R-Left, ...); a pad without the standard mapping names its buttons Button<n>.
   */
  function padDown(pad) {
    const standard = pad.mapping === "standard";
    const held = [];
    [...(pad.buttons || [])].forEach((button, index) => {
      if (button && (button.pressed || button.value > TRIGGER)) {
        held.push(`${PAD}${standard && index < PAD_BUTTONS.length ? PAD_BUTTONS[index] : `Button${index}`}`);
      }
    });
    if (standard) {
      const axes = pad.axes || [];
      for (const [stick, x, y] of PAD_STICKS) {
        const across = axes[x] || 0;
        const down = axes[y] || 0;
        if (across < -DEAD_ZONE) {
          held.push(`${PAD}${stick}-Left`);
        }
        if (across > DEAD_ZONE) {
          held.push(`${PAD}${stick}-Right`);
        }
        if (down < -DEAD_ZONE) {
          held.push(`${PAD}${stick}-Up`);
        }
        if (down > DEAD_ZONE) {
          held.push(`${PAD}${stick}-Down`);
        }
      }
    }
    return held;
  }

  /**
   * @param {Array<string>} before the buttons held at the last poll.
   * @param {Array<string>} now the buttons held now.
   * @returns {Array<string>} the buttons pressed since: a held button counts once, never again until released.
   */
  const padEdges = (before, now) => now.filter((key) => !before.includes(key));

  return {PAD, PAD_BUTTONS, DEAD_ZONE, isPad, views, effective, holder, bind, unbind, reset, add, move, padStore, padDown, padEdges};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Keymap;
}
