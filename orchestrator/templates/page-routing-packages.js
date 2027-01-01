  const PACKAGE_EVENTS = {package: "Package finished", question: "New question", red: "Tests red", slow: "Line slow", merged: "Merged", broken: "Package broken"};
  const PACKAGE_LEVELS = {general: "every package", repositories: "repository", orders: "order"};
  const PACKAGE_NUMBERS = {answers: ["Answers without your click", 0, 3], keep_days: ["Days until its file goes", 1, 3650]};

  /**
   * @param {Object} draft the routing setting being edited.
   * @returns {Array[]} [level, name, entry] of every level that has a row: the general one, then repositories and orders.
   */
  function packageLevels(draft) {
    const held = {general: {}, repositories: {}, orders: {}, ...draft.cloud.packages};
    const named = (level) => Object.entries(held[level]).map(([name, entry]) => [level, name, entry]);
    return [["general", "", held.general], ...named("repositories"), ...named("orders")];
  }

  function packageLevelRow([level, name, entry], at, redraw) {
    const who = name || PACKAGE_LEVELS[level];
    const number = ([field, [label, min, max]]) => h("td", {}, h("input", {class: "field", type: "number", name: `package-${field}-${at}`, "aria-label": `${label}, ${who}`, min, max, value: entry[field] ?? "", placeholder: "inherit"}));
    const events = h("fieldset", {class: "package-events", disabled: entry.calls ? null : true, "aria-label": `Calls of ${who}`}, Object.entries(PACKAGE_EVENTS).map(([event, label]) => h("label", {class: "check"},
      h("input", {type: "checkbox", name: `package-calls-${event}-${at}`, checked: !entry.calls || entry.calls.includes(event) ? true : null}), ` ${label}`)));
    const own = h("input", {type: "checkbox", name: `package-own-${at}`, checked: entry.calls ? true : null, on: {change: (event) => {
      events.disabled = !event.currentTarget.checked;
    }}});
    return h("tr", {"data-package-level": who}, h("th", {scope: "row"}, name ? `${PACKAGE_LEVELS[level]} ${name}` : "Every package"), Object.entries(PACKAGE_NUMBERS).map(number),
      h("td", {}, h("label", {class: "check"}, own, " own choice"), events), h("td", {}, name ? dropButton(`the ${PACKAGE_LEVELS[level]} ${name}`, () => redraw((next) => delete next.cloud.packages[level][name])) : null));
  }

  /**
   * @param {Map<string, HTMLElement>} fields the fields of the Routing form by name.
   * @param {Object} draft the routing setting being edited.
   * @returns {Object} {packages}: what the form holds for each level, a field left empty not in it.
   */
  function formPackages(fields, draft) {
    const packages = {general: {}, repositories: {}, orders: {}};
    packageLevels(draft).forEach(([level, name], at) => {
      const numbers = Object.keys(PACKAGE_NUMBERS).map((field) => [field, fields.get(`package-${field}-${at}`).value.trim()]).filter(([, value]) => value).map(([field, value]) => [field, Number(value)]);
      const calls = Object.keys(PACKAGE_EVENTS).filter((event) => fields.get(`package-calls-${event}-${at}`).checked);
      const entry = {...Object.fromEntries(numbers), ...(fields.get(`package-own-${at}`).checked ? {calls} : {})};
      if (name) {
        packages[level][name] = entry;
      } else {
        packages[level] = entry;
      }
    });
    return {packages};
  }

  /**
   * @param {Object} next the routing setting the form holds.
   * @returns {Object} it as the hub keeps it, without an agent profile or a package that sets nothing and without the
   * cloud packages when no level sets anything; a signature over any other form is refused.
   */
  function savedRouting(next) {
    const filled = (rows) => Object.fromEntries(Object.entries(rows).filter(([, row]) => Object.keys(row).length));
    const kept = {...next, agents: filled(next.agents), packages: filled(next.packages)};
    const {packages, ...cloud} = next.cloud;
    return Object.keys(filled({...packages})).length ? kept : {...kept, cloud};
  }

  /**
   * @param {Object} draft the routing setting being edited.
   * @param {Function} redraw takes a change of the setting the form holds and draws the form again.
   * @returns {HTMLElement} what counts for the packages of the cloud agents on each level, saved with the routing.
   */
  function packageLevelTable(draft, redraw) {
    const add = (level) => adder(PACKAGE_LEVELS[level], (name) => redraw((next) => {
      next.cloud.packages[level][name] = next.cloud.packages[level][name] || {};
    }));
    return levelTable("Cloud packages", ["Level", ...Object.values(PACKAGE_NUMBERS).map(([label]) => label), "Who is called for", ""], packageLevels(draft).map((row, at) => packageLevelRow(row, at, redraw)),
      h("div", {class: "stack-tight"}, h("p", {class: "muted"}, "The most exact entry wins, field by field. A finer level gives fewer answers without your click, never more."), add("repositories"), add("orders")));
  }
