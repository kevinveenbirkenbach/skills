from __future__ import annotations

from hub_e2e_kit import FITS, HELPERS, OVERLAP, SCREENS

LANDS = {**{screen: screen for screen in SCREENS}, "resources": "resources/overview"}
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  await until(() => !(text(document.querySelector("#main .space-note")) || "").startsWith("Loading") && !all("#main .empty h2").some((title) => text(title).endsWith("…")), 8000);
  const badge = (button) => {
    const next = button.nextElementSibling;
    const found = button.querySelector(".badge") || (next && next.matches(".badge-pill") ? next.querySelector(":scope > a.badge:not(.badge-running)") : null);
    return found && !found.hidden ? text(found) : null;
  };
  const icons = all("svg.bi").filter((svg) => !svg.closest(".sprite"));
  const banner = document.getElementById("mayday");
  return {
    hash: location.hash,
    title: document.title,
    h1: text(document.querySelector("header.top h1")),
    header: all("header.top > .tools button[id], header.top > button[id]").map((button) => button.id),
    tabs: all("#tabs > .tab-group > button").map(name),
    subs: all("#tabs .tab-flyout:not([hidden]) button").map(name),
    badges: Object.fromEntries(all("#tabs > .tab-group > button").map((button) => [button.id, badge(button)])),
    banner: banner.hidden ? null : banner.querySelector(".text").title,
    rail: Boolean(document.getElementById("rail")),
    views: flyoutViews().map(name),
    layouts: all(':is(#main, #page-tools, #dock-filter) [aria-label="Layout"] button').map(name),
    chips: flyoutViews("stream").map(name),
    menus: all(":is(#page-tools, #dock-filter) details.menu > summary").map(name),
    time: document.getElementById("rates").dataset.window || "",
    fields: all("#strip-fields > .strip-field").map((node) => node.id),
    custom: Boolean(document.querySelector(':is(#page-tools, #dock-filter) details.menu input[type="datetime-local"]')),
    toolbar: all(':is(#main, #page-tools) [role="toolbar"][aria-label="Controls"] > *').map((node) => name(node.tagName === "DETAILS" ? node.querySelector("summary") : node.querySelector("button") || node)),
    radio: (() => {
      const box = document.querySelector("#main .radio-page");
      return box ? {channels: [...box.querySelector("form.composer select").options].map((option) => option.value)} : null;
    })(),
    composers: all("form.composer").map((form) => (form.closest(".radio-page") ? "radio" : "other")),
    inbox: all("#main .inbox-list > li").length,
    icons: icons.length,
    unlabelled: icons.map((svg) => svg.parentElement.closest(':not([aria-hidden="true"])')).filter((owner) => !text(owner) && !((owner.getAttribute("title") || owner.getAttribute("data-tip")) && owner.getAttribute("aria-label"))).map((owner) => owner.outerHTML.slice(0, 160)),
    broken: all("svg.bi use").filter((use) => !document.getElementById(use.getAttribute("href").slice(1))).map((use) => use.getAttribute("href")),
    states: all("#main span.state").map(name),
    deletes: all('#main button[aria-label="Delete"], #page-tools button[aria-label="Delete all merged"]').map((button) => [name(button), button.disabled, button.title]),
    spawn: all("#main .spawn-tree li").map((item) => [item.dataset.kind, item.dataset.running || null]),
    marks: all("#main svg.chart .node").length,
    note: text(document.querySelector("#main .space-note")),
    canvas: Boolean(document.querySelector("#main .graph3d canvas")),
    org: all("#main .org-chart .org-row[data-office]").map((row) => [row.dataset.office, text(row.querySelector(".org-holder"))]),
    toggles: all("#main .org-toggle").map((button) => [name(button), button.getAttribute("aria-expanded")]),
    order: all("#main .agent-order li").map((item) => item.dataset.name),
    taskFilters: (() => {
      const panel = document.getElementById("task-filter");
      if (panel) {
        Funnel.open("status");
      }
      const found = all('#task-filter [aria-label="Task filters"] [data-filter]').map((label) => [label.dataset.filter, String(label.querySelector("input").checked), text(label.querySelector(".count"))]);
      if (panel) {
        panel.open = false;
      }
      return found;
    })(),
    taskRows: all("#main .task-row").length ? await pagedAll(() => all("#main .task-row").map((row) => [row.dataset.task, row.classList.contains("open-work")])) : [],
    columns: await (async () => {
      const cards = all("#main .kanban-cell").length ? [...new Map((await boardPages(() => all("#main .kanban-cell .task-card[data-task]").map((card) => [card.closest(".kanban-cell").dataset.column, card.dataset.task]))).flat().map((item) => [item.join(), item])).values()] : [];
      return all("#main .task-column").map((column) => [column.dataset.column, cards.filter(([at]) => at === column.dataset.column).map(([, task]) => task)]);
    })(),
    matrix: [all("#main table.matrix thead th").length, all("#main table.matrix tbody tr").length, all("#main table.matrix td .letter").map(text).join("")],
    flows: all("#main .task-row").length ? (await pagedAll(() => all("#main .flow").map((flow) => [flow.closest("[data-task]") ? flow.closest("[data-task]").dataset.task : null, flow.getAttribute("aria-label"), flow.dataset.flow]))).map((entry) => entry[2]) : all("#main .flow").map((flow) => flow.dataset.flow),
    flowEdges: all("#main svg.chart path.flow").map((path) => path.dataset.side),
    openWork: all("#main .open-work").length,
    panel: all("#drawer, .drawer, #main aside, #main .panel, #main .graph-body").length,
    nodeChips: all("#main .space-list, #main .chip[data-node]").length,
    wide: document.documentElement.scrollWidth > window.innerWidth + 1,
    tall: document.documentElement.scrollHeight > window.innerHeight,
  };
})()""".replace("@HELPERS@", HELPERS)
INBOX_CHIP = """(async () => {@HELPERS@
  const chip = (id) => document.querySelector(`#task-filter [aria-label="Task filters"] [data-filter="${id}"]`);
  location.hash = "#tasks/operator";
  await until(() => document.querySelector("#main .inbox-list"), 4000);
  await openTaskMenu("task-filter", "status");
  await rest();
  const inbox ={hash: location.hash, items: all("#main .inbox-list > li").length, counted: Number(text(chip("waits").querySelector(".count"))), pressed: String(chip("waits").querySelector("input").checked), current: all("#tabs button[aria-current=page]:not(.tab-flyout button)").map(name)};
  await openTaskMenu("task-filter", "status");
  await rest();
  chip("waiting").querySelector("input").click();
  await until(() => location.hash.startsWith("#tasks/list"), 4000);
  await rest();
  await openTaskMenu("task-filter", "status");
  await rest();
  chip("held").querySelector("input").click();
  await until(() => location.hash.includes("held"), 4000);
  await rest();
  return {inbox, back: {hash: location.hash, rows: all("#main .task-row").map((row) => [row.dataset.task, text(row.querySelector(".pill"))])}};
})()""".replace("@HELPERS@", HELPERS)
ACTIONS = """(async () => {@HELPERS@
  const press = async (key) => {
    document.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true}));
    await rest();
    return location.hash;
  };
  const found = {keys: [await press("3"), await press("4"), await press("5"), await press("1"), await press("2")]};
  document.getElementById("settings-open").click();
  await rest();
  found.ambience = all(".sheet-box form > section:first-child button").map((button) => button.id);
  found.sections = all(".sheet-box form.settings > section > h3").map(text);
  found.radioFields = all('.sheet-box [aria-label="Squelch"], .sheet-box [aria-label="Classes"], .sheet-box [aria-label="Speakers"], .sheet-box [aria-label="Mode"], .sheet-box .sound-row, .sheet-box .stream-row').length;
  found.settingsUnlabelled = all(".sheet-box svg.bi").map((svg) => svg.parentElement).filter((owner) => !text(owner) && !(owner.getAttribute("title") && owner.getAttribute("aria-label"))).length;
  document.querySelector(".sheet-head button").click();
  document.getElementById("palette-open").click();
  await rest();
  found.palette = all(".palette-list li > span:first-child").map(text);
  document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  await pickView("stream", "funk");
  (await need("a sender to open on the radio stream", () => document.querySelector('#main button.linkish[title^="Open "]'))).click();
  await rest();
  found.popup = all("#popup input[type=radio]").map((input) => [input.value, input.checked]);
  found.popupUnlabelled = all("#popup svg.bi").map((svg) => svg.parentElement).filter((owner) => !text(owner) && !(owner.getAttribute("title") && owner.getAttribute("aria-label"))).length;
  found.leader = [document.getElementById("popup").open, document.querySelector("#popup .leader line").getAttribute("display")];
  return found;
})()""".replace("@HELPERS@", HELPERS)
POPUPS = """
  const dialog = document.getElementById("popup");
  const box = dialog.querySelector(".popup-box");
  const line = dialog.querySelector(".leader line");
  const click = (target) => target.dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true}));
  const tint = document.createElement("i");
  tint.style.color = "var(--alarm)";
  document.body.append(tint);
  const red = getComputedStyle(tint).color;
  tint.remove();
  const tall = () => document.documentElement.scrollHeight > innerHeight;
  const look = (node) => ({picked: node.classList.contains("picked"), size: Math.round(node.querySelector("circle").getBoundingClientRect().width), red: getComputedStyle(node.querySelector("circle")).fill === red});
  const opened = (node) => {
    const rect = box.getBoundingClientRect();
    const spot = node.querySelector("circle").getBoundingClientRect();
    const covers = spot.left < rect.right && spot.right > rect.left && spot.top < rect.bottom && spot.bottom > rect.top;
    const ends = line.getAttribute("display") === "none" ? null : ["x1", "y1", "x2", "y2"].map((key) => Number(line.getAttribute(key)));
    return {
      open: dialog.open, fade: [dialog.classList.contains("fade"), getComputedStyle(dialog).animationName], title: text(box.querySelector(".panel-title")), opacity: Number(getComputedStyle(box).opacity), line: ends, covers,
      onBox: Boolean(ends) && (Math.abs(ends[2] - rect.left) < 1 || Math.abs(ends[2] - rect.right) < 1 || Math.abs(ends[3] - rect.top) < 1 || Math.abs(ends[3] - rect.bottom) < 1),
      inside: rect.left >= 0 && rect.top >= 0 && rect.right <= innerWidth && rect.bottom <= innerHeight,
      tall: tall(), wide: document.documentElement.scrollWidth > innerWidth + 1, panel: all("#drawer, .drawer, #main aside, #main .panel, #main .graph-body").length,
    };
  };
  const away = async (pick) => {
    const rect = box.getBoundingClientRect();
    const [, x, y] = [[rect.left, rect.left / 2, innerHeight / 2], [innerWidth - rect.right, (rect.right + innerWidth) / 2, innerHeight / 2], [rect.top, innerWidth / 2, rect.top / 2], [innerHeight - rect.bottom, innerWidth / 2, (rect.bottom + innerHeight) / 2]].sort((a, b) => b[0] - a[0])[0];
    const outside = (await until(() => document.elementFromPoint(x, y) === dialog && dialog, 3000)) || document.elementFromPoint(x, y);
    click(outside);
    await rest();
    return {...look(pick()), open: dialog.open, outside: outside === dialog};
  };
"""
POPUP_ORBIT = """(async () => {@HELPERS@@POPUPS@
  const pick = () => document.querySelector('#main svg .node[data-pick="s2"]');
  if (!(await until(pick, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const before = look(pick());
  const flat = !tall();
  click(pick());
  await rest();
  const art = box.querySelector(".popup-head .avatar.big");
  const face = art ? {key: art.dataset.face, svg: Boolean(art.querySelector("svg.face-art .mouth")), text: art.textContent} : null;
  const shown = {...opened(pick()), ...look(pick()), sections: [...all(".agent-tab", box), ...all(".agent-fold > summary", box)].map((head) => head.firstChild.textContent), composer: Boolean(box.querySelector("form textarea")), offices: box.querySelector(".agent-offices").getAttribute("aria-label"), face};
  const gone = await away(pick);
  click(pick());
  await rest();
  const again = dialog.open;
  (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  const escaped = {...look(pick()), open: dialog.open, again};
  click(pick());
  await rest();
  return {before, flat, shown, gone, escaped, last: dialog.open};
})()""".replace("@HELPERS@", HELPERS).replace("@POPUPS@", POPUPS)
POPUP_ARTIFACT = """(async () => {@HELPERS@@POPUPS@
  const first = await until(() => document.querySelector('#main svg .node[data-pick^="branch:"]'), 8000);
  if (!first) {
    return {error: text(document.getElementById("main"))};
  }
  const id = first.dataset.pick;
  const pick = () => all("#main svg .node[data-pick]").find((node) => node.dataset.pick === id);
  const before = look(pick());
  const flat = !tall();
  click(pick());
  await rest();
  const shown = {...opened(pick()), ...look(pick()), label: first.getAttribute("aria-label").split(",")[0]};
  const gone = await away(pick);
  click(pick());
  await rest();
  return {before, flat, shown, gone, last: dialog.open};
})()""".replace("@HELPERS@", HELPERS).replace("@POPUPS@", POPUPS)
PICK_3D = """(async () => {@HELPERS@
  const field = await until(() => document.querySelector('#page-tools input[aria-label="Find a node"]'), 8000);
  const ready = await until(() => document.querySelector("#main .graph3d canvas") && !text(document.querySelector("#main .space-note")).startsWith("Loading"), 8000);
  if (!field || !ready) {
    return {error: text(document.querySelector("#main .graph"))};
  }
  const type = async (value) => {
    field.value = value;
    field.dispatchEvent(new Event("input", {bubbles: true}));
    await rest();
    return all("#page-tools .hits .chip").map((chip) => [chip.dataset.hit, text(chip)]);
  };
  const tree = await (await fetch("/api/tree", {cache: "no-store"})).json();
  const found = {empty: await type(""), twins: tree.repos.flatMap((repo) => repo.branches).filter((branch) => branch.name === "main").length, twin: await type("main"), hits: await type("@QUERY@")};
  found.flat = document.documentElement.scrollHeight <= innerHeight;
  const chip = all("#page-tools .hits .chip").find((node) => node.dataset.hit.startsWith("@PREFIX@"));
  if (!chip) {
    return {error: found};
  }
  chip.click();
  const dialog = document.getElementById("popup");
  const line = dialog.querySelector(".leader line");
  const host = () => document.querySelector("#main .graph3d");
  await until(() => dialog.open && host().dataset.picked && line.getAttribute("display") !== "none", 15000);
  found.opened = {
    open: dialog.open, title: text(dialog.querySelector(".popup-box .panel-title")), label: text(chip), hit: chip.dataset.hit, picked: host().dataset.picked || null,
    line: line.getAttribute("display") !== "none", lists: all("#main .space-list, #main .chip[data-node]").length, flat: document.documentElement.scrollHeight <= innerHeight,
  };
  dialog.dispatchEvent(new MouseEvent("click", {bubbles: true}));
  await until(() => !dialog.open && !host().dataset.picked, 5000);
  found.closed = {open: dialog.open, picked: host().dataset.picked || null};
  chip.click();
  await rest();
  return found;
})()""".replace("@HELPERS@", HELPERS)
RULES_OVERLAP = """(async () => {@HELPERS@@CLASHES@
  const open = document.querySelector(".sheet-head button");
  if (open) {
    open.click();
  }
  await controlsTab("rules");
  (await until(() => document.querySelector("#main [data-new-rule]"), 8000)).click();
  const rules = await until(() => document.querySelector("#sheet .rule-form"), 8000);
  const kind = rules.querySelector("select");
  const found = {};
  for (const value of ["decision", "review", "ask"]) {
    kind.value = value;
    kind.dispatchEvent(new Event("change", {bubbles: true}));
    await rest();
    found[value] = {...clashes(rules), labels: all("label", rules).filter(shown).map(words)};
  }
  return found;
})()""".replace("@HELPERS@", HELPERS).replace("@CLASHES@", OVERLAP)
SETTINGS_OVERLAP = """(async () => {@HELPERS@@CLASHES@
  document.getElementById("main").dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: 40, clientY: 40}));
  const menu = await until(() => document.querySelector(".ctx-menu:not([hidden])"), 3000);
  const item = menu ? all(".ctx-item", menu).find((node) => text(node.querySelector(".ctx-label")) === "Location and colors …") : null;
  if (!item) {
    return {error: "no Location and colors item in the right-click menu"};
  }
  item.click();
  const settings = await until(() => document.querySelector(".sheet-box form.sky-settings"), 8000);
  const theme = all("select", settings).find((select) => [...select.options].some((option) => option.value === "custom"));
  theme.value = "custom";
  theme.dispatchEvent(new Event("change", {bubbles: true}));
  await rest();
  const place = all("section", settings).find((section) => text(section.querySelector("h3")) === "Location");
  place.scrollIntoView({block: "start"});
  return clashes(settings);
})()""".replace("@HELPERS@", HELPERS).replace("@CLASHES@", OVERLAP)
PRESENCE_HELPERS = """
  const states = () => all("#main .presence:not(label)").map((node) => node.dataset.state).sort();
  const statusMenu = () => {
    const menu = all(':is(#main, #page-tools) [role="toolbar"] details.menu').find((node) => name(node.querySelector("summary")) === "Status");
    menu.open = true;
    return menu;
  };
  const looks = (menu) => all("input[data-look]", menu).map((input) => [input.dataset.look, input.checked]);
  const graph3d = async (faces) => {
    const box = await until(() => {
      const found = document.querySelector("#main .graph3d");
      return found && found.dataset.faces !== undefined && (faces === null || found.dataset.faces === faces) ? found : null;
    }, 15000);
    return box ? [Number(box.dataset.faces), Number(box.dataset.badges)] : null;
  };
"""
PRESENCE_WALK = """(async () => {@HELPERS@@PRESENCE@
  const views = {};
  for (const view of ["orbit", "chord", "swimlane", "tree", "hierarchy"]) {
    location.hash = `#agents/${view}`;
    await screenShown(6000);
    await until(() => all("#main .presence:not(label)").length, 6000);
    await rest();
    views[view] = states();
  }
  location.hash = "#agents/orbit";
  await screenShown(6000);
  const node = await until(() => document.querySelector('#main svg .node[data-pick="s1"]'), 6000);
  const motion = getComputedStyle(node.querySelector(".presence .glyph")).animationName;
  node.dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const mark = await until(() => document.querySelector("#popup .presence"), 4000);
  const profile = mark ? [mark.dataset.state, text(mark), mark.getAttribute("aria-label")] : null;
  (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  location.hash = "#agents/3d";
  const shown = await graph3d(null);
  const menu = statusMenu();
  const before = looks(menu);
  menu.querySelector('input[data-look="working"]').click();
  menu.querySelector('input[data-look="faces"]').click();
  const hidden = await graph3d("0");
  location.hash = "#agents/orbit";
  await screenShown(6000);
  await until(() => document.querySelector('#main svg .node[data-pick="s2"]'), 6000);
  await rest();
  return {views, motion, profile, shown, before, hidden, orbit: states(), @FITS@};
})()""".replace("@HELPERS@", HELPERS).replace("@PRESENCE@", PRESENCE_HELPERS).replace("@FITS@", FITS)
PRESENCE_READ = """(async () => {@HELPERS@@PRESENCE@
  await until(() => document.querySelector('#main svg .node[data-pick="s2"]'), 8000);
  await rest();
  const menu = statusMenu();
  const kept = {boxes: looks(menu), orbit: states()};
  menu.querySelector('input[data-look="working"]').click();
  menu.querySelector('input[data-look="faces"]').click();
  await rest();
  const back = states();
  location.hash = "#agents/3d";
  return {...kept, back, restored: await graph3d(null)};
})()""".replace("@HELPERS@", HELPERS).replace("@PRESENCE@", PRESENCE_HELPERS)
CAMERA = """(async () => {@HELPERS@
  const ready = await until(() => window.e2eGraphs && document.querySelector("#main .graph3d canvas") && !text(document.querySelector("#main .space-note")).startsWith("Loading"), 15000);
  if (!ready) {
    return {error: text(document.querySelector("#main .graph"))};
  }
  const graph = window.e2eGraphs[window.e2eGraphs.length - 1];
  const position = () => {
    const at = graph.cameraPosition();
    return [at.x, at.y, at.z];
  };
  const places = () => graph.graphData().nodes.flatMap((node) => [node.x, node.y, node.z]);
  const still = async (read, slack = 1e-6) => {
    const was = read();
    await painted(5);
    return read().every((value, index) => Math.abs(value - was[index]) <= slack);
  };
  await needWithin(15000, "the end of the first layout and of its camera flight", async () => places().every(Number.isFinite) && (await still(places, 0)) && still(position));
  let [fed, stops] = [0, 0];
  const stopped = graph.onEngineStop();
  graph.onEngineStop(() => {
    stops += 1;
    stopped();
  });
  const feed = graph.graphData;
  graph.graphData = function (...args) {
    fed += args.length;
    return feed.apply(graph, args);
  };
  const built = position();
  const canvas = document.querySelector("#main .graph3d canvas");
  const rect = canvas.getBoundingClientRect();
  for (let turn = 0; turn < 4; turn += 1) {
    canvas.dispatchEvent(new WheelEvent("wheel", {deltaY: -120, clientX: rect.left + rect.width / 2, clientY: rect.top + rect.height / 2, bubbles: true, cancelable: true}));
    await painted(4);
  }
  await need("a camera at rest after the wheel", () => still(position));
  const moved = position();
  const refreshes = [];
  for (let round = 0; round < 2; round += 1) {
    const [feeds, ends] = [fed, stops];
    document.dispatchEvent(new Event("visibilitychange"));
    const rebuilt = Boolean(await until(() => fed > feeds, 8000));
    const settled = Boolean(await until(() => stops > ends, 10000));
    await need("a camera at rest after the refresh", () => still(position));
    refreshes.push({rebuilt, settled, camera: position()});
  }
  all("#page-tools button").find((button) => name(button) === "Reset view").click();
  await need("a camera at rest after the reset", () => still(position));
  return {hooked: typeof stopped === "function", built, moved, refreshes, reset: position()};
})()""".replace("@HELPERS@", HELPERS)
