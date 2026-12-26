  const MASTER_POLL = 60000;
  const MASTER_WAIT = 5000;
  const MASTER_STALL = 900;
  const MASTER_RISKS = {
    low: {icon: "bi-shield-check", label: "Low risk", colour: "blue", preset: "starts ticked", words: "Safe: caches, scratch and dead jobs the owner re-creates or re-checks"},
    medium: {icon: "bi-shield-exclamation", label: "Medium risk", colour: "orange", preset: "starts ticked", words: "Merged or unused: gone for good, nothing in use"},
    high: {icon: "bi-exclamation-octagon", label: "High risk", colour: "red", preset: "starts unticked", words: "Data: volumes and stores that may still matter"},
  };
  const MASTER_RANK = {low: 1, medium: 2, high: 3};
  const MASTER_OWNERS = {"kvb-cleanup": "bi-brush", "kvb-pkgmgr-gc": "bi-box-seam", "kvb-org-queue-cleanup": "bi-list-task", "kvb-skill-cleanup": "bi-puzzle", "i8-cleanup": "bi-boxes", "kvb-org-rasci": "bi-journal-text"};
  const MASTER_OWNER_ICON = "bi-tools";
  const MASTER_PLANNERS = {pkgmgr: "kvb-pkgmgr-gc", skills: "kvb-skill-cleanup"};
  const MASTER_SUDO = "runs in your terminal (sudo)";
  const MASTER_APPLY = "Apply signs what deletes outside /tmp; the host re-checks every item first";
  const MASTER_AGE = "Planned: the age of the stored plan; opening shows it, only ↻ Plan plans again";
  const MASTER_LINKS = [
    {href: "#artifacts/tree", icon: "bi-git", label: "Branch delete sheet", hint: "Branch delete sheet"},
    {href: "#rules/schedules", icon: "bi-clock-history", label: "Queue cleanup schedule", hint: "Queue cleanup schedule (Controls → Schedules)"},
  ];
  const MASTER_LABELS = {done: ["done", "ok"], refused: ["refused", "bad"], failed: ["failed", "bad"]};
  const MASTER_KINDED = /^[a-z][a-z-]*:/;
  const MASTER_LOOKS = ["neutral", "relevant", "danger"];
  const MASTER_SOURCES = {disk: "Disk", ram: "RAM", swap: "Swap"};
  const MASTER_CLICK = "click opens the master cleanup";
  const master = {view: null, ticks: new Set(), seen: new Set(), opened: new Map(), problem: "", dom: null, asking: false, plans: 0, timer: 0};

  /**
   * @param {Object} raw the hub's storage level (274): {level, red, source, value, band, limit}; any field may be missing.
   * @returns {Object} the same with level one of MASTER_LOOKS (else neutral), red from 0 to 1, source a key of
   * MASTER_SOURCES or "", value and limit numbers or null, band a string.
   */
  function masterStorage(raw) {
    const data = raw && typeof raw === "object" ? raw : {};
    const number = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);
    return {
      level: MASTER_LOOKS.includes(data.level) ? data.level : "neutral",
      red: Math.min(1, Math.max(0, number(data.red) || 0)),
      source: Object.hasOwn(MASTER_SOURCES, data.source) ? data.source : "",
      value: number(data.value),
      band: typeof data.band === "string" ? data.band : "",
      limit: number(data.limit),
    };
  }

  /**
   * @param {Object} storage masterStorage().
   * @returns {string} the button's tooltip: the deciding source, its value and its band, e.g. "Swap 87 % (stop 85 %)",
   * then what a click opens.
   */
  function masterTitle(storage) {
    const percent = (value) => `${Number(value.toFixed(1))} %`;
    const said = storage.source && storage.value !== null && storage.band && storage.limit !== null
      ? `${MASTER_SOURCES[storage.source]} ${percent(storage.value)} (${storage.band} ${percent(storage.limit)})`
      : "Storage: no reading against limits.json";
    return `${said} · ${MASTER_CLICK}`;
  }

  /**
   * @param {Object} raw one plan item: master.py's {id, area, name, risk, owner, breaks, size_bytes, signed, fingerprint,
   * operator, earliest} or pkgmgr cleanup's {provider, kind, name, risk, size_bytes, owner, breaks, sudo, reason}
   * (233); any field may be missing.
   * @returns {Object} the sheet's row {id, owner, risk, name, state, size_bytes, breaks, signed, fingerprint, operator};
   * an unknown risk counts as high, a missing text is "", a missing size null; operator marks a sudo item, which the
   * row shows by the terminal icon instead of words in its state.
   */
  function masterItem(raw) {
    const kind = String(raw.kind || raw.area || "");
    const name = raw.name === null || raw.name === undefined ? "" : String(raw.name);
    const sudo = Boolean(raw.operator || raw.sudo);
    const when = raw.earliest ? `from ${new Date(raw.earliest * 1000).toLocaleTimeString()}` : "";
    return {
      id: String(raw.id || `${kind}:${name}`),
      owner: String(raw.owner || raw.provider || ""),
      risk: MASTER_RANK[raw.risk] ? raw.risk : "high",
      name: kind && name && !MASTER_KINDED.test(name) ? `${kind}: ${name}` : name || kind,
      state: [when, String(raw.reason || raw.breaks || "")].filter(Boolean).join(" · "),
      size_bytes: typeof raw.size_bytes === "number" ? raw.size_bytes : null,
      breaks: String(raw.breaks || ""),
      signed: raw.signed !== false,
      fingerprint: String(raw.fingerprint || ""),
      operator: sudo,
    };
  }

  /**
   * @param {Object} data the hub's master view.
   * @returns {Object} {items, warnings, pending, planning, requested, generated, storage, missing}; generated is the stored
   * plan's generated_at in epoch seconds, null without one.
   */
  function masterAdapt(data) {
    const list = (value) => (Array.isArray(value) ? value : []);
    return {
      items: list(data.items).filter((raw) => raw && typeof raw === "object").map(masterItem),
      warnings: list(data.warnings).map(String),
      pending: list(data.pending).map(String),
      planning: Boolean(data.planning),
      requested: typeof data.requested === "number" ? data.requested : null,
      generated: typeof data.generated_at === "number" && !data.missing ? data.generated_at : null,
      storage: masterStorage(data.storage),
      missing: Boolean(data.missing),
    };
  }

  /**
   * @param {boolean} request true asks the host to plan now, false only reads the plan it has.
   * @returns {Promise<Object>} {view, problem}: the adapted view or null with the reason it did not load.
   */
  async function masterSource(request) {
    const found = request ? await sendJson("/api/master/plan", {}) : await getJson("/api/master");
    if (found.ok && found.data) {
      return {view: masterAdapt(found.data), problem: ""};
    }
    return {view: null, problem: `The plan did not load: ${`${found.status} ${found.text}`.trim().slice(0, 200)}`};
  }

  function seedMaster(items) {
    const ids = new Set(items.map((item) => item.id));
    for (const item of items) {
      if (!master.seen.has(item.id) && item.risk !== "high") {
        master.ticks.add(item.id);
      }
      master.seen.add(item.id);
    }
    master.ticks = new Set([...master.ticks].filter((id) => ids.has(id)));
  }

  const masterPlanning = () => master.asking || Boolean(master.view && master.view.planning);

  /**
   * @param {boolean} request as in masterSource(); an answer to a read that began before the newest answer to a plan request is dropped.
   */
  async function fetchMaster(request) {
    const plans = master.plans;
    const found = await masterSource(request);
    if (!request && plans !== master.plans) {
      return;
    }
    if (found.view) {
      master.view = found.view;
      seedMaster(found.view.items);
    }
    master.problem = found.problem;
    if (request) {
      master.plans += 1;
      master.asking = false;
    }
    drawMasterIcon();
    drawMasterList();
    masterFollow();
  }

  function masterFollow() {
    window.clearTimeout(master.timer);
    if (master.dom && master.dom.list.isConnected && masterPlanning()) {
      master.timer = window.setTimeout(() => fetchMaster(false), MASTER_WAIT);
    }
  }

  function drawMasterIcon() {
    const button = document.getElementById("master-open");
    if (!button) {
      return;
    }
    const storage = master.view ? master.view.storage : masterStorage(null);
    button.dataset.level = storage.level;
    button.style.setProperty("--master-red", `${Math.round(storage.red * 100)}%`);
    button.title = masterTitle(storage);
  }

  const masterSize = (item) => (item.size_bytes === null ? dash(null) : bytesText(item.size_bytes));
  const masterBytes = (items) => items.reduce((sum, item) => sum + (item.size_bytes || 0), 0);
  const masterOwnerIcon = (owner) => icon(MASTER_OWNERS[owner] || MASTER_OWNER_ICON);

  /**
   * @param {Object[]} items the adapted items.
   * @returns {Object[]} one {owner, items, bytes, sized} per owner, owners by name and the unnamed last, items by risk
   * then name; bytes sums the known sizes, sized tells whether any is known.
   */
  function masterGroups(items) {
    const owners = new Map();
    for (const item of items) {
      owners.set(item.owner, [...(owners.get(item.owner) || []), item]);
    }
    const order = (a, b) => MASTER_RANK[a.risk] - MASTER_RANK[b.risk] || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0);
    return [...owners].map(([owner, rows]) => ({owner, items: [...rows].sort(order), bytes: masterBytes(rows), sized: rows.some((row) => row.size_bytes !== null)}))
      .sort((a, b) => Number(!a.owner) - Number(!b.owner) || a.owner.localeCompare(b.owner));
  }

  /**
   * @param {Object[]} items the adapted items.
   * @param {Set<string>} ticks the ticked ids.
   * @param {string} risk the key of MASTER_RISKS whose head icon was clicked.
   * @returns {Set<string>} new ticks: every item of that risk unticked when all of them were ticked, else all of them
   * ticked; ticks of the other risks stay.
   */
  function masterToggle(items, ticks, risk) {
    const ids = items.filter((item) => item.risk === risk).map((item) => item.id);
    const all = ids.length > 0 && ids.every((id) => ticks.has(id));
    const next = new Set(ticks);
    for (const id of ids) {
      if (all) {
        next.delete(id);
      } else {
        next.add(id);
      }
    }
    return next;
  }

  /**
   * @param {number} ticked the known bytes of the ticked items.
   * @param {number} total the known bytes of the whole plan.
   * @returns {number} the footer bar's width from 0 to 1: ticked over total, 0 while the total is 0.
   */
  const masterShare = (ticked, total) => (total > 0 ? Math.min(1, Math.max(0, ticked / total)) : 0);

  /**
   * @param {Object} group a masterGroups() entry.
   * @returns {boolean} whether the group shows its items: the operator's last click on its head, else open while it has
   * a ticked item.
   */
  const masterOpen = (group) => (master.opened.has(group.owner) ? master.opened.get(group.owner) : group.items.some((item) => master.ticks.has(item.id)));

  function masterRiskIcon(risk) {
    const look = MASTER_RISKS[risk];
    return h("span", {class: "master-risk-icon", "data-risk": risk, role: "img", ...named(look.label, `${look.label} (${look.colour}): ${look.words}`)}, icon(look.icon));
  }

  function masterRow(item) {
    const box = h("input", {type: "checkbox", checked: master.ticks.has(item.id), "aria-label": dash(item.name)});
    box.addEventListener("change", () => {
      if (box.checked) {
        master.ticks.add(item.id);
      } else {
        master.ticks.delete(item.id);
      }
      drawMasterTicks();
    });
    master.dom.boxes.set(item.id, box);
    const sudo = item.operator ? h("span", {class: "master-sudo", role: "img", ...named(MASTER_SUDO)}, icon("bi-terminal")) : null;
    return h("tr", {class: "master-item", "data-id": item.id, "data-risk": item.risk},
      h("td", {class: "master-tick"}, box),
      h("td", {class: "master-risk"}, masterRiskIcon(item.risk)),
      h("td", {class: "master-name", title: item.breaks || null}, h("code", {}, dash(item.name))),
      h("td", {class: "master-state", title: item.state || null}, sudo, dash(item.state)),
      h("td", {class: "master-size"}, masterSize(item)));
  }

  /**
   * @param {Object[]} items the adapted items.
   * @returns {HTMLElement} the risk column's head: one icon button per risk, its tooltip naming the class and its preset
   * tick; a click ticks or unticks the whole class by masterToggle().
   */
  function masterRiskHeads(items) {
    return h("div", {class: "master-riskheads", role: "group", "aria-label": "Risk"}, Object.entries(MASTER_RISKS).map(([risk, look]) => {
      const head = h("button", {type: "button", class: "btn ghost icon-only master-riskhead", "data-risk": risk, disabled: !items.some((item) => item.risk === risk),
        ...named(`${look.label}: tick or untick all`, `${look.label} (${look.colour}), ${look.preset}: ${look.words}. A click ticks every ${risk} item, or unticks them all when all are ticked.`)}, icon(look.icon));
      head.addEventListener("click", () => {
        master.ticks = masterToggle(master.view ? master.view.items : [], master.ticks, risk);
        drawMasterTicks();
      });
      master.dom.heads.set(risk, head);
      return head;
    }));
  }

  function masterGroup(group) {
    const toggle = h("button", {type: "button", class: "master-owner-toggle", "aria-expanded": "true"}, icon("bi-chevron-down", "master-chevron"), masterOwnerIcon(group.owner),
      h("strong", {}, dash(group.owner)), h("span", {class: "muted"}, ` · ${group.items.length} ${group.items.length === 1 ? "item" : "items"} · ${group.sized ? bytesText(group.bytes) : dash(null)}`));
    const rows = group.items.map(masterRow);
    toggle.addEventListener("click", () => {
      master.opened.set(group.owner, !masterOpen(group));
      drawMasterTicks();
    });
    const body = h("tbody", {class: "master-owner", "data-owner": group.owner}, h("tr", {class: "master-owner-head"}, h("th", {scope: "rowgroup", colspan: "5"}, toggle)), rows);
    master.dom.groups.push({group, body, toggle, rows});
    return body;
  }

  function masterTable(items) {
    return h("table", {class: "master-table"},
      h("thead", {}, h("tr", {}, h("th", {scope: "col", class: "master-tick", "aria-label": "Tick"}), h("th", {scope: "col", class: "master-risk"}, masterRiskHeads(items)), h("th", {scope: "col"}, "Name"), h("th", {scope: "col"}, "State"), h("th", {scope: "col", class: "master-size"}, "Size"))),
      masterGroups(items).map(masterGroup));
  }

  /**
   * @returns {HTMLElement} the planning line in icons, no sentence: each owner a partial plan still waits for as its icon
   * with a spinner (the recycle icon while no source is known yet), the minutes since the request from the first
   * minute on, and after MASTER_STALL seconds a warning icon whose tooltip says the host has not answered.
   */
  function masterWaiting() {
    const view = master.view;
    const since = view && view.requested ? Math.max(0, Math.floor(nowSeconds() - view.requested)) : 0;
    const minutes = Math.floor(since / 60);
    const owners = view && view.pending.length ? view.pending.map((source) => MASTER_PLANNERS[source] || source) : [""];
    const planner = (owner) => h("span", {class: "master-planner", "data-owner": owner, role: "img", ...named(owner ? `${owner} plans` : "The host plans")},
      owner ? masterOwnerIcon(owner) : icon("bi-recycle"), h("span", {class: "wait-spin", "aria-hidden": "true"}));
    return h("p", {class: "master-planning", role: "status", "aria-label": "Planning"}, owners.map(planner),
      minutes ? h("span", {class: "muted master-since", title: `Planning for ${minutes} min`}, `${minutes} min`) : null,
      since > MASTER_STALL ? h("span", {class: "master-stall", role: "img", ...named("The host has not answered yet: its plan timer may be off")}, icon("bi-exclamation-triangle")) : null);
  }

  /**
   * @returns {HTMLElement|null} the stored plan's age (303): a clock icon and when() of its generated_at, which ticks on
   * and names the exact time in its tooltip; null while the host has stored no plan.
   */
  function masterAge() {
    const generated = master.view ? master.view.generated : null;
    return generated === null ? null : h("p", {class: "muted master-age", "data-tip": MASTER_AGE}, icon("bi-clock-history"), when(generated));
  }

  function drawMasterTicks() {
    if (!master.dom) {
      return;
    }
    const items = master.view ? master.view.items : [];
    for (const [id, box] of master.dom.boxes) {
      box.checked = master.ticks.has(id);
    }
    for (const {group, body, toggle, rows} of master.dom.groups) {
      const open = masterOpen(group);
      body.dataset.open = String(open);
      toggle.setAttribute("aria-expanded", String(open));
      for (const row of rows) {
        row.hidden = !open;
      }
    }
    for (const [risk, head] of master.dom.heads) {
      const ticked = items.filter((item) => item.risk === risk).map((item) => master.ticks.has(item.id));
      head.setAttribute("aria-pressed", ticked.length && ticked.every(Boolean) ? "true" : ticked.some(Boolean) ? "mixed" : "false");
    }
    const picked = items.filter((item) => master.ticks.has(item.id));
    const [bytes, total] = [masterBytes(picked), masterBytes(items)];
    const share = masterShare(bytes, total);
    master.dom.fill.style.setProperty("--master-share", `${Math.round(share * 1000) / 10}%`);
    master.dom.bar.setAttribute("aria-valuenow", String(Math.round(share * 100)));
    master.dom.bar.setAttribute("aria-valuetext", `${bytesText(bytes)} of ${bytesText(total)}`);
    master.dom.total.textContent = bytesText(bytes);
    master.dom.total.title = `${picked.length} ticked, at least ${bytesText(bytes)} of ${bytesText(total)}`;
    master.dom.apply.disabled = !picked.length;
  }

  function drawMasterList() {
    if (!master.dom || !master.dom.list.isConnected) {
      return;
    }
    const items = master.view ? master.view.items : [];
    const planning = masterPlanning();
    Object.assign(master.dom, {boxes: new Map(), groups: [], heads: new Map()});
    const shown = [
      master.problem ? h("p", {class: "muted master-problem", role: "status"}, master.problem) : null,
      planning ? masterWaiting() : null,
      masterAge(),
      ...(master.view ? master.view.warnings : []).map((warning) => h("p", {class: "muted master-warning"}, warning)),
      items.length ? masterTable(items) : null,
      items.length || planning || !master.view ? null : h("p", {class: "muted master-empty"}, "Nothing to clean up."),
    ];
    master.dom.list.replaceChildren(...shown.filter(Boolean));
    drawMasterTicks();
  }

  async function applyMaster(outcome) {
    const picked = master.view.items.filter((item) => master.ticks.has(item.id));
    const signable = picked.filter((item) => item.signed).map((item) => ({kind: "master", id: item.id, fingerprint: item.fingerprint}));
    const signed = signable.length ? await proofFor(signable, "Clean up", undefined, signable.map((item) => SignItems.items.master(item.id, item.fingerprint))) : null;
    if (signable.length && signed === null) {
      outcome.replaceChildren(h("p", {class: "muted"}, "Not signed: nothing was handed over."));
      return false;
    }
    const result = await sendJson("/api/master", {items: picked.map((item) => ({id: item.id, fingerprint: item.fingerprint})), proof: signed ? signed.proof : null});
    if (!result.ok || !result.data) {
      toast("Master cleanup: not possible", fail(result), false);
      outcome.replaceChildren(h("p", {class: "muted"}, `${result.status} ${result.text}`.trim()));
      return false;
    }
    outcome.replaceChildren(h("p", {class: "muted", "data-master": result.data.id}, `Handed to the host (job ${result.data.id}); each owner re-checks its items before it deletes.`));
    followJob(`/api/master/${encodeURIComponent(result.data.id)}`, outcome, Date.now(), (data) => {
      const {good, lines} = showJob(data, outcome, "name", MASTER_LABELS);
      toast(`Master cleanup: ${good ? "done" : "not everything done"}`, lines, good);
      fetchMaster(false);
    });
    return true;
  }

  function openMaster() {
    const outcome = h("div", {class: "mini", "aria-live": "polite"});
    const apply = h("button", {type: "button", class: "btn primary", title: MASTER_APPLY}, icon("bi-recycle"), "Apply");
    const plan = h("button", {type: "button", class: "btn ghost icon-only", ...named("Plan", "Plan: run every owner's dry run now; opening this sheet never does")}, icon("bi-arrow-clockwise"));
    plan.addEventListener("click", () => {
      master.asking = true;
      drawMasterList();
      fetchMaster(true);
    });
    const fill = h("span", {class: "master-bar-fill"});
    master.dom = {
      list: h("div", {class: "stack master-list", "aria-live": "polite"}), total: h("span", {class: "muted master-total"}), apply, fill,
      bar: h("span", {class: "master-bar", role: "meter", "aria-label": "Ticked size of the plan", "aria-valuemin": "0", "aria-valuemax": "100"}, fill),
      boxes: new Map(), groups: [], heads: new Map(),
    };
    apply.addEventListener("click", async () => {
      apply.disabled = true;
      if (!await applyMaster(outcome)) {
        apply.disabled = false;
      }
    });
    openSheet("Master cleanup", [
      master.dom.list,
      outcome,
      h("div", {class: "actions master-actions"}, master.dom.bar, master.dom.total, h("span", {class: "spacer"}),
        h("nav", {class: "master-links", "aria-label": "Related cleanups"}, MASTER_LINKS.map((link) => h("a", {class: "btn ghost icon-only", href: link.href, ...named(link.label, link.hint)}, icon(link.icon)))),
        plan, btn("Cancel", "btn ghost", closeSheet), apply),
    ], true);
    onSheetLeave(() => {
      window.clearTimeout(master.timer);
      master.asking = false;
      master.dom = null;
    });
    drawMasterList();
    fetchMaster(false);
  }

  function startMaster() {
    const button = document.getElementById("master-open");
    if (!button) {
      return;
    }
    button.addEventListener("click", openMaster);
    fetchMaster(false);
    window.setInterval(() => fetchMaster(false), MASTER_POLL);
  }
