  const ALLOW_EXPIRY_DAYS = [1, 7, 30];
  const ALLOW_EXPIRY_DEFAULT = 7;

  /**
   * @param {Function} changed runs after the operator changed the expiry.
   * @returns {Object} {node, date}: the Time-bound switch with its date field and day chips; the last day the rule runs
   * on as the date field writes it, "" while the switch is off.
   */
  function allowExpiry(changed) {
    const expires = h("input", {class: "field", type: "date", "aria-label": "Expires on"});
    const bound = h("input", {type: "checkbox", role: "switch", class: "switch", "aria-label": "Time-bound"});
    const chips = ALLOW_EXPIRY_DAYS.map((days) => h("button", {type: "button", class: "btn small ghost allow-expiry", "data-days": String(days), "aria-pressed": "false", on: {click: () => {
      press(days);
      changed();
    }}}, days === 1 ? "1 day" : `${days} days`));
    const dated = h("div", {class: "allow-expiry-row"}, h("label", {}, "Expires on", expires), h("span", {class: "allow-expiries", role: "group", "aria-label": "Expires after"}, chips));
    function press(days) {
      expires.value = localInput((Date.now() + days * DAY * 1000) / 1000).slice(0, 10);
      chips.forEach((chip, index) => chip.setAttribute("aria-pressed", String(ALLOW_EXPIRY_DAYS[index] === days)));
    }
    dated.hidden = true;
    bound.addEventListener("change", () => {
      dated.hidden = !bound.checked;
      if (bound.checked) {
        press(ALLOW_EXPIRY_DEFAULT);
      }
      changed();
    });
    expires.addEventListener("input", () => {
      chips.forEach((chip) => chip.setAttribute("aria-pressed", "false"));
      changed();
    });
    return {node: h("div", {class: "allow-time"}, h("label", {class: "check"}, bound, "Time-bound"), dated), date: () => (bound.checked ? expires.value : "")};
  }

  /**
   * @param {string} date a last day as the date field writes it, "" for a rule that never ends.
   * @param {number} never the hub's expiry of a rule that never ends, so the payload it offers is the one the page sends.
   * @returns {number} never for "", else the end of that day in epoch seconds; 0 for a broken date, which the hub refuses.
   */
  function allowEnd(date, never) {
    const end = date ? Date.parse(`${date}T23:59:59`) / 1000 : never;
    return Number.isFinite(end) ? end : 0;
  }

  /**
   * @param {Array<Object>} scopes the {kind, scope} entries the hub offers for the ask, narrowest first.
   * @param {string} start the scope the hub drafted.
   * @param {Function} changed runs after the operator picked a chip or edited the scope.
   * @returns {Object} {node, field, read}: one checkmark chip per offered scope, pressed while the field holds its
   * scope; the typed scope of For experts, which a chip fills and which stays editable; what reads the scope.
   */
  function allowScope(scopes, start, changed) {
    const field = h("input", {class: "field", type: "text", "aria-label": "Scope", value: start, "data-history": "rule-scope"});
    const label = (kind) => `${kind.charAt(0).toUpperCase()}${kind.slice(1)}`;
    const chips = scopes.map((entry) => h("button", {type: "button", class: "chip allow-scope", "data-scope": entry.kind, "data-tip": entry.scope, "aria-pressed": "false", on: {click: () => {
      field.value = entry.scope;
      mark();
      changed();
    }}}, label(entry.kind)));
    function mark() {
      chips.forEach((chip, index) => {
        const pressed = scopes[index].scope === field.value.trim();
        chip.setAttribute("aria-pressed", String(pressed));
        chip.replaceChildren(...(pressed ? [icon("bi-check-lg"), label(scopes[index].kind)] : [label(scopes[index].kind)]));
      });
    }
    field.addEventListener("input", mark);
    mark();
    return {node: h("div", {class: "row allow-scopes", role: "group", "aria-label": "Where the rule applies"}, chips), field, read: () => field.value.trim()};
  }
