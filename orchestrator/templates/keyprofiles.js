const KeyProfiles = (() => {
  "use strict";
  const FORMAT = "kvb-orchestrator.key-profile";
  const PROFILE_ID = /^[a-z0-9][a-z0-9-]{0,39}$/;
  const SHIPPED = [
    {id: "standard", label: "Standard", keys: {}},
    {id: "left", label: "Left cluster", keys: {"match-undo": ["y"], "focus-undo": ["y"]}},
    {id: "right", label: "Right mirror", keys: {
      "match-mode": ["i"], "focus-close": ["i"], "match-card-before": ["o"], "focus-card-before": ["o"], "match-later": ["p"],
      "match-accept": ["k"], "focus-fine": ["k"], "match-card-after": ["l"], "focus-card-after": ["l"], "match-reject": ["\u00f6"], "focus-flag": ["\u00f6"],
      "match-overview": [","], "match-select-all": ["."], "focus-select-all": ["."], "match-undo": ["-"], "focus-undo": ["-"], "match-accept-all": ["Shift+k"],
      "match-github": ["Shift+o"], "match-labels": ["Shift+l"],
    }},
    {id: "xbox360", label: "Xbox 360", keys: {
      "match-accept": ["pad:A"], "focus-fine": ["pad:A"], "match-reject": ["pad:B"], "focus-flag": ["pad:B"], "close": ["pad:B"],
      "match-later": ["pad:X"], "focus-skip": ["pad:X"], "match-overview": ["pad:Y"], "focus-overview": ["pad:Y"],
      "match-card-before": ["pad:LB"], "focus-card-before": ["pad:LB"], "match-card-after": ["pad:RB"], "focus-card-after": ["pad:RB"],
      "match-file-before": ["pad:LT"], "focus-before": ["pad:LT"], "match-file-after": ["pad:RT"], "focus-after": ["pad:RT"],
      "focus-release": ["pad:Start"], "match-undo": ["pad:Back"], "focus-undo": ["pad:Back"], "match-select-all": ["pad:RS"], "focus-select-all": ["pad:RS"],
      "palette": ["pad:Home"], "harbour-left": ["pad:R-Left"], "harbour-right": ["pad:R-Right"], "harbour-up": ["pad:R-Up"], "harbour-down": ["pad:R-Down"],
    }},
  ];
  const DEFAULT_ACTIVE = ["standard", "left", "right"];
  const slot = (page, key) => JSON.stringify([page, key]);
  const same = (one, other) => one.length === other.length && one.every((key, index) => key === other[index]);

  /**
   * @param {Array<object>} profiles the profiles to merge, each {id, label, keys: action id to the keys it adds}.
   * @returns {Map<string, Array<string>>} action id to every key the profiles add, in profile order without repeats.
   */
  function added(profiles) {
    const found = new Map();
    for (const profile of profiles) {
      for (const [id, keys] of Object.entries(profile.keys)) {
        found.set(id, [...new Set([...(found.get(id) || []), ...keys])]);
      }
    }
    return found;
  }

  /**
   * @param {Array<object>} actions the shortcut table, the views of Keymap.views() appended.
   * @param {Array<object>} profiles the active profiles.
   * @returns {Array<object>} the actions with each profile key appended to its action; a key a profile gives an action
   * leaves every other action of the same scope, so a profile takes a key rather than share it.
   */
  function merge(actions, profiles) {
    const extra = added(profiles);
    const pageOf = new Map(actions.map((item) => [item.id, item.page]));
    const taken = new Set([...extra].flatMap(([id, keys]) => keys.map((key) => slot(pageOf.get(id), key))));
    return actions.map((item) => {
      const own = extra.get(item.id) || [];
      const keys = [...new Set([...item.keys.filter((key) => own.includes(key) || !taken.has(slot(item.page, key))), ...own])];
      return same(keys, item.keys) ? item : {...item, keys};
    });
  }

  /**
   * @param {Array<object>} table the merged actions.
   * @param {Array<Array>} scopes Shortcuts.SCOPES: [id, title, isPage].
   * @param {Function} overlaps Shortcuts.overlaps(item, other): whether two actions answer one key at once, so two
   * actions of different modes share a key without a clash.
   * @returns {Array<string>} every key two actions of one scope answer at once, and every single key of a page that
   * also leads a sequence there or in the general scope; a page's own key over a general one is no clash, the page's
   * runs.
   */
  function clashes(table, scopes, overlaps) {
    const found = [];
    for (const [scope, , isPage] of scopes) {
      const owners = new Map();
      table.filter((item) => item.page === scope).forEach((item) => item.keys.forEach((key) => owners.set(key, [...(owners.get(key) || []), item])));
      const leads = table.filter((item) => item.page === scope || (isPage && item.page === "general")).flatMap((item) => item.keys).filter((key) => key.includes(" ")).map((key) => key.split(" ")[0]);
      for (const [key, items] of owners) {
        const taken = items.filter((item) => items.some((other) => other !== item && overlaps(item, other)));
        if (taken.length) {
          found.push(`${scope}: ${key} taken by ${taken.map((item) => item.id).join(", ")}`);
        }
        if (!key.includes(" ") && leads.includes(key)) {
          found.push(`${scope}: ${key} is also the lead of a sequence`);
        }
      }
    }
    return found;
  }

  /**
   * @param {object} value what this browser kept: {active: profile ids, own: imported profiles}.
   * @returns {object} its well-formed part, the shipped default when nothing was kept.
   */
  function stateOf(value) {
    if (!value || typeof value !== "object" || !Array.isArray(value.active)) {
      return {active: [...DEFAULT_ACTIVE], own: []};
    }
    const own = Array.isArray(value.own) ? value.own.flatMap((one) => {
      try {
        return [parse(JSON.stringify({format: FORMAT, ...one}))];
      } catch {
        return [];
      }
    }) : [];
    return {active: value.active.filter((id) => typeof id === "string"), own};
  }

  /**
   * @param {object} state a stateOf() value.
   * @param {object} [templates] keys.templates of the view store: profile id to {label, keys}, saved on the server.
   * @returns {Array<object>} the shipped profiles, then the imported ones, then the server templates, each id once, the
   * first one listed winning; a template carries server: true.
   */
  function listed(state, templates = {}) {
    const found = [];
    const add = (profile) => {
      if (!found.some((one) => one.id === profile.id)) {
        found.push(profile);
      }
    };
    [...SHIPPED, ...state.own].forEach(add);
    Object.entries(templates).forEach(([id, template]) => add({id, label: template.label, keys: template.keys, server: true}));
    return found;
  }

  /**
   * @param {object} state a stateOf() value.
   * @param {object} [templates] keys.templates of the view store.
   * @returns {Array<object>} the profiles it switches on, in listed() order.
   */
  const active = (state, templates = {}) => listed(state, templates).filter((profile) => state.active.includes(profile.id));

  /**
   * @param {object} templates keys.templates of the view store.
   * @param {object} profile a listed profile.
   * @returns {object} the templates with the profile saved under its id, an older one of that id replaced.
   */
  const template = (templates, profile) => ({...templates, [profile.id]: {label: profile.label, keys: profile.keys}});

  /**
   * @param {object} state a stateOf() value.
   * @param {string} id a profile id.
   * @returns {object} the state with the profile switched on or off; several stay on at once.
   */
  function toggle(state, id) {
    const on = state.active.includes(id);
    return {...state, active: on ? state.active.filter((one) => one !== id) : [...state.active, id]};
  }

  /**
   * @param {object} profile {id, label, keys}.
   * @returns {string} the profile as the JSON file the Controls tab exports.
   */
  const serialize = (profile) => JSON.stringify({format: FORMAT, id: profile.id, label: profile.label, keys: profile.keys}, null, 2);

  /**
   * @param {string} text an exported profile.
   * @returns {object} {id, label, keys}: the profile again.
   * @throws {Error} on text that is no JSON, of another format, with an ill-formed id or a key list that is no list of
   * strings.
   */
  function parse(text) {
    const value = JSON.parse(text);
    if (!value || value.format !== FORMAT || typeof value.id !== "string" || !PROFILE_ID.test(value.id) || typeof value.label !== "string" || !value.label.trim()) {
      throw new Error("Not a key profile of this hub");
    }
    if (!value.keys || typeof value.keys !== "object" || Array.isArray(value.keys) || !Object.values(value.keys).every((keys) => Array.isArray(keys) && keys.every((key) => typeof key === "string" && key))) {
      throw new Error("The profile's keys are not lists of keys");
    }
    return {id: value.id, label: value.label.trim(), keys: Object.fromEntries(Object.entries(value.keys).map(([id, keys]) => [id, [...keys]]))};
  }

  /**
   * @param {object} state a stateOf() value.
   * @param {object} profile a parsed profile.
   * @returns {object} the state with the profile kept and switched on, an imported one of the same id replaced.
   */
  function adopt(state, profile) {
    const own = [...state.own.filter((one) => one.id !== profile.id), profile];
    return {own, active: state.active.includes(profile.id) ? state.active : [...state.active, profile.id]};
  }

  return {SHIPPED, DEFAULT_ACTIVE, merge, clashes, stateOf, listed, active, template, toggle, serialize, parse, adopt};
})();
if (typeof module === "object" && module.exports) {
  module.exports = KeyProfiles;
}
