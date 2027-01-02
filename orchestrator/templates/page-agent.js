  const AGENT_TAB_KEY = "kvb-orchestrator.agent-tab";
  const AGENT_FOLLOW_PX = 24;
  const NIGHT_CURRENT = {day: "Resume", drain: "Drain", suspend: "Suspend"};
  const COVER_FACE = 96;
  const RANK_STEPS = [[-1, "bi-caret-up-fill", "Up"], [1, "bi-caret-down-fill", "Down"]];

  /**
   * @param {string[]} order the signed agent order (305), state.agent_order.
   * @param {string} name an agent's name.
   * @returns {string} its rank in the agent dialog's priority row (353), as "#3 of 14"; "Not ranked" while the order
   * lacks it.
   */
  const rankText = (order, name) => (order.includes(name) ? `#${order.indexOf(name) + 1} of ${order.length}` : "Not ranked");

  /**
   * @param {string[]} signed the signed agent order.
   * @param {string[]} order the order the next signature is for, the signed one while none waits.
   * @param {string} name an agent's name.
   * @returns {string} its signed rank, as "#3 of 14"; while a move waits for the passkey "#3 of 14 → #1, not signed".
   */
  const rankShown = (signed, order, name) => (signed.indexOf(name) === order.indexOf(name) ? rankText(signed, name) : `${rankText(signed, name)} → #${order.indexOf(name) + 1}, not signed`);

  /**
   * @param {string[]} order the signed agent order.
   * @param {string} name an agent's name.
   * @param {number} step -1 one rank up, 1 one rank down.
   * @returns {string[]|null} order with name swapped with its neighbour that way; null past either end and while the
   * order lacks it.
   */
  const rankMoved = (order, name, step) => {
    const [at, to] = [order.indexOf(name), order.indexOf(name) + step];
    if (at < 0 || to < 0 || to >= order.length) {
      return null;
    }
    const next = [...order];
    [next[at], next[to]] = [next[to], next[at]];
    return next;
  };

  /**
   * @param {string[]} offices the agent's offices.
   * @param {number} room how many of them fit the dialog's office line as chips.
   * @returns {Object} {shown, more, tip}: the offices drawn as chips, the "+N" chip's text, "" while all fit, and its
   * tooltip, the rest (353).
   */
  const officeSplit = (offices, room) => {
    const rest = offices.slice(room);
    return {shown: offices.slice(0, room), more: rest.length ? `+${rest.length}` : "", tip: rest.join(", ")};
  };

  function history(key) {
    const known = (people()[key] || {names: [nameOf(key)]}).names;
    const radio = state.radio.filter((row) => row.source === key || row.targets.includes(key)).map((row) => ({ts: row.ts, mine: row.from === HUMAN, who: row.from, text: row.text, readers: row.readers, acks: row.acks}));
    const sent = state.messages.filter((message) => known.includes(message.to) || message.to === "*").map((message) => ({ts: message.created_ts, mine: true, who: HUMAN, text: message.upload ? `${message.text}\n📎 ${message.upload}` : message.text, id: message.id, voice: message.voice, readers: message.readers, acks: message.acks}));
    const hubIds = new Set(sent.map((entry) => entry.id));
    const relayed = radio.filter((entry) => !(entry.who === HUMAN && [...hubIds].some((id) => entry.text.includes(`[kvb-orchestrator msg ${id}]`))));
    return [...relayed, ...sent].sort((a, b) => a.ts - b.ts).slice(-80);
  }

  function drawAgent() {
    if (!agentDom) {
      return;
    }
    const node = state.graph.nodes.find((entry) => entry.id === ui.agent);
    const tasks = node ? node.tasks : [];
    const claims = node ? node.claims : [];
    const part = state.night_parts[ui.agent] || state.night;
    agentDom.night.replaceChildren(...[presenceMark(ui.agent, true), pill(...(NIGHT[part] || [part, "neutral"]))].filter(Boolean));
    const current = NIGHT_CURRENT[part] || "";
    for (const button of agentDom.nightRow.querySelectorAll(".agent-menu button")) {
      button.setAttribute("aria-current", String(button.textContent.trim() === current));
    }
    const name = nameOf(ui.agent);
    drawAgentCover(name);
    drawAgentRank(name);
    fitOffices(agentDom.offices, claims.map((claim) => claim.office));
    agentDom.info.replaceChildren(
      h("h3", {}, "Tasks", counter(tasks.length)),
      tasks.length ? h("ul", {class: "mini"}, tasks.map((task) => h("li", {},
        h("div", {class: "row"}, h("code", {}, task.task), status(task.status)),
        h("span", {}, dash(task.title)),
        h("span", {class: "roles"}, [task.worker ? "Worker" : "", task.letters ? `Roles ${task.letters}` : ""].filter(Boolean).join(" · "))))) : h("p", {class: "muted"}, "No open tasks."),
      claimFold(claims));
    const rows = history(ui.agent);
    agentDom.history.replaceChildren(rows.length
      ? h("div", {}, rows.map((row) => h("div", {class: `bubble ${row.mine ? "mine" : "theirs"}`}, h("span", {class: "muted"}, `${row.who} · `, when(row.ts)), mentionNodes(row.text), voiceReplay(row.voice), readerRow(row))))
      : h("p", {class: "muted"}, "No history in the chosen time range."));
    placePopup();
    followHistory();
  }

  function claimFold(claims) {
    const open = Boolean(agentDom.info.querySelector("details.agent-fold[data-fold='claims'][open]"));
    return h("details", {class: "agent-fold", "data-fold": "claims", open}, h("summary", {}, "Claims", counter(claims.length)),
      claims.length ? h("ul", {class: "mini"}, claims.map((claim) => h("li", {},
        h("div", {class: "row"}, h("code", {}, claim.office), claim.beat === null ? null : h("span", {class: "muted"}, "Pulse ", when(claim.beat))),
        h("span", {}, dash(claim.work)),
        h("span", {class: "muted"}, `${dash(claim.runtime)} · since ${dash(claim.since)}`)))) : h("p", {class: "muted"}, "No claims."));
  }

  /**
   * @param {HTMLElement} row the dialog's office line, one line wide.
   * @param {string[]} offices the agent's offices.
   * Draws them as chips (353), as many as fit the line; the rest give way to a "+N" chip whose tooltip lists them.
   */
  function fitOffices(row, offices) {
    row.setAttribute("aria-label", offices.length ? `Offices: ${offices.join(", ")}` : "No office");
    if (!offices.length) {
      row.replaceChildren(h("span", {class: "muted"}, "No office"));
      return;
    }
    for (let room = offices.length; room >= 0; room -= 1) {
      const split = officeSplit(offices, room);
      row.replaceChildren(...split.shown.map((office) => h("span", {class: "chip agent-office"}, office)),
        ...(split.more ? [h("span", {class: "chip agent-office-more", role: "img", ...named(`${split.more} offices: ${split.tip}`, split.tip)}, split.more)] : []));
      if (room === 0 || row.scrollWidth <= row.clientWidth) {
        return;
      }
    }
  }

  const rankMove = {order: null, timer: 0};
  const rankOrder = () => rankMove.order || state.agent_order;

  /**
   * @param {string} name an agent's name.
   * @param {number} step -1 one rank up, 1 one rank down.
   * Moves it one rank in the agent order, for ▲ and ▼ of the dialog's priority row and its ring 1 menu alike (353, 359).
   * The passkey signs once, PRIORITY_SETTLE ms after the last step, only the final order; steps that lead back to the
   * signed order ask for no signature, and one past either end moves nothing.
   */
  function agentRankStep(name, step) {
    const next = rankMoved(rankOrder(), name, step);
    if (!next) {
      return;
    }
    window.clearTimeout(rankMove.timer);
    const moved = !orderSame(next, state.agent_order);
    Object.assign(rankMove, {order: moved ? next : null, timer: moved ? window.setTimeout(() => signRankMove(name, next), PRIORITY_SETTLE) : 0});
    drawAgent();
  }

  async function signRankMove(name, order) {
    await signAgentOrder(`Priority ${name}`, order);
    if (rankMove.order === order) {
      rankMove.order = null;
    }
    drawAgent();
    drawAgentOrder();
  }

  /**
   * @param {string} name an agent's name.
   * @returns {Object} {row, rank, steps, profile}: the dialog's priority row (353): its rank in the agent order, ▲ and ▼,
   * which move it one rank (agentRankStep()), and its priority profile as a menu whose pick signs ring 1 of its avatar;
   * drawAgent() fills each.
   */
  function agentRankRow(name) {
    const rank = h("span", {class: "agent-rank", "data-agent-rank": ""});
    const steps = RANK_STEPS.map(([step, glyph, word]) => iconBtn(glyph, `${word} one rank`, "btn small ghost agent-rank-step", () => agentRankStep(name, step),
      `${word}: move ${name} one rank ${word.toLowerCase()} in the agent order, signed with the passkey 1.5 s after the last step`));
    const profile = h("details", {class: "menu agent-profile", "data-agent-profile": name},
      h("summary", {class: "btn small agent-chip", ...named("Priority profile", `Priority profile of ${name}: ring 1 of its avatar; a pick signs it with the passkey`)}, h("span", {}), caret()),
      h("div", {class: "menu-box agent-menu", role: "group", "aria-label": "Priority profile"}));
    return {row: h("div", {class: "agent-rank-row"}, rank, steps, profile), rank, steps, profile};
  }

  /**
   * @param {string} name the dialog's agent.
   * Fills its priority row: the rank, beside it the one it moves to until the passkey signed, ▲ and ▼ disabled where they cannot move it, the profile and the menu of every
   * priority profile and Normal, the current one marked; rebuilt only when either changed, so an open menu keeps focus.
   */
  function drawAgentRank(name) {
    const order = rankOrder();
    agentDom.rank.textContent = rankShown(state.agent_order, order, name);
    agentDom.steps.forEach((button, at) => {
      button.disabled = !rankMoved(order, name, RANK_STEPS[at][0]);
    });
    const mode = agentPriority(name);
    const modes = priorityModes();
    const key = JSON.stringify([mode, modes]);
    if (agentDom.profile.dataset.drawn === key) {
      return;
    }
    agentDom.profile.dataset.drawn = key;
    agentDom.profile.querySelector("summary > span").textContent = priorityLabel(mode);
    agentDom.profile.querySelector(".menu-box").replaceChildren(...modes.map((one) => h("button", {type: "button", class: "btn small ghost", "data-mode": one, "aria-current": String(one === mode),
      on: {click: async () => {
        agentDom.profile.open = false;
        await pickAgentPriority(name, one);
        drawAgent();
      }}}, priorityLabel(one))));
  }

  /**
   * @param {string} name the dialog's agent.
   * @param {Object} rings its principalRings().
   * @returns {string[]} AvatarRings.tips() of its rings (359): its priority profile with its place in the avatar cycle
   * and its rank in the agent order, its isolation with the probe, and its state.belts entry against the hub's belts.
   */
  function agentRingTips(name, rings) {
    const mode = agentPriority(name);
    const [modes, order] = [priorityModes(), state.agent_order];
    return AvatarRings.tips({
      priority: {label: priorityLabel(mode), at: modes.indexOf(mode) + 1, of: modes.length, rank: order.indexOf(name) + 1, ranks: order.length},
      isolation: {isolation: rings.isolation, probe: rings.probe},
      belt: {held: beltHeld(agentKey(name)), names: state.humans.belt.names},
    });
  }

  /**
   * @param {string} name the dialog's agent.
   * Draws its avatar on the cover band in its belt colour (353), each ring with its own tooltip and right-click menu
   * (359, AvatarRings.hits()), again only when its rings, its rank or a tooltip changed.
   */
  function drawAgentCover(name) {
    const rings = principalRings(name);
    agentDom.band.setAttribute("data-belt", rings.belt ? rings.belt.id : "");
    const tips = agentRingTips(name, rings);
    const key = JSON.stringify([rings, rankText(state.agent_order, name), tips]);
    if (agentDom.faceKey !== key) {
      agentDom.faceKey = key;
      const face = ringedFace(name, true, {badge: AvatarBadge.CONTEXTS.detail, px: COVER_FACE});
      const box = face.matches(".avatar-rings") ? face : face.querySelector(".avatar-rings");
      if (box) {
        AvatarRings.hits(box, tips, name);
      }
      agentDom.faceBox.replaceChildren(face);
    }
  }

  /**
   * @param {string} name the dialog's agent.
   * @returns {Object[]} ring 1's menu (359, decision 2): every priority profile and Normal, the current one ticked, a
   * pick signed as in the profile menu (pickAgentPriority()), then Rank up and Rank down (agentRankStep()).
   */
  function priorityRingItems(name) {
    const mode = agentPriority(name);
    const profiles = priorityModes().map((one) => ({label: priorityLabel(one), hint: one === mode ? "its profile now" : `ring 1 turns ${priorityLabel(one)}, signed with the passkey`, icon: one === mode ? "bi-check-lg" : null,
      run: async () => {
        if (one !== mode) {
          await pickAgentPriority(name, one);
        }
        drawAgent();
      }}));
    const steps = RANK_STEPS.map(([step, glyph, word]) => ({label: `Rank ${word.toLowerCase()}`, icon: glyph, run: () => agentRankStep(name, step),
      hint: rankMoved(rankOrder(), name, step) ? `move ${name} one rank ${word.toLowerCase()} in the agent order, signed with the passkey` : `${name} cannot move ${word.toLowerCase()}: ${rankShown(state.agent_order, rankOrder(), name)}`}));
    return [...profiles, ...steps];
  }

  /**
   * @param {string} name the dialog's agent.
   * @returns {Object[]} ring 2's read-only menu (359, decision 2): the measured isolation and what would raise it, each
   * copying its words, since isolation follows how the agent runs and nothing here changes it.
   */
  function isolationRingItems(name) {
    const rings = principalRings(name);
    const words = AvatarRings.isolationWords(rings.isolation, rings.probe);
    return [`Measured: ${words.colour}, ${words.level}`, `Raise: ${words.raise}`].map((text) => ({label: text, hint: "copies these words; isolation follows how the agent runs", group: "share", run: () => ctxCopy(text)}));
  }

  /**
   * @param {string} name the dialog's agent.
   * @param {string} belt one of the hub's belts, "" to hand the belt back to the score.
   * Signs it into the agent's belt field (311, decision 8) with the passkey: the item the hub's state names for the
   * agent (state.agent_belts), then reloads, so ring 3 shows the override.
   */
  async function signAgentBelt(name, belt) {
    const slot = (state.agent_belts || {})[name];
    const label = belt ? `Belt ${belt} for ${name}` : `Belt of ${name} back to the score`;
    if (!slot) {
      toast(`${label}: not possible`, [`The hub names no belt key for ${name}.`], false);
      return;
    }
    const fields = {principal: slot.principal, belt};
    if (await principalSigned("/api/humans/belt/sign", "/api/humans/belt", fields, fields, label, [{kind: state.humans.belt.kind, ...fields, key: slot.key, after: slot.after}])) {
      await load();
      drawAgent();
    }
  }

  /**
   * @param {string} name the dialog's agent.
   * @returns {Object[]} ring 3's menu (359, decision 2): every belt and Score, the signed one ticked, Score while none
   * is signed; a pick signs the agent's belt field (signAgentBelt()), the signed one again signs nothing.
   */
  function beltRingItems(name) {
    const held = beltHeld(agentKey(name));
    const signed = ((state.agent_belts || {})[name] || {signed: ""}).signed;
    const hint = (belt) => (belt === signed ? "its signed override now" : held && held.belt === belt ? "shown now; signs it as the override with the passkey" : `overrides the score with ${belt}, signed with the passkey`);
    const pick = (belt) => () => (belt === signed ? null : signAgentBelt(name, belt));
    return [...state.humans.belt.names.map((belt) => ({label: belt, hint: hint(belt), icon: belt === signed ? "bi-check-lg" : null, run: pick(belt)})),
      {label: "Score", hint: signed ? "clears the signed override, signed with the passkey: the score or belts.yml decides" : "no signed override: the score or belts.yml decides", icon: signed ? null : "bi-check-lg", run: pick("")}];
  }

  const RING_MENUS = {priority: priorityRingItems, isolation: isolationRingItems, belt: beltRingItems};

  /**
   * @param {string} name the agent a ring of the agent dialog's avatar belongs to.
   * @param {string} ring its AvatarRings.RINGS name.
   * @returns {Object[]} the entries of that ring's own menu (359), none for an unknown ring.
   */
  const agentRingItems = (name, ring) => (Object.hasOwn(RING_MENUS, ring) ? RING_MENUS[ring](name) : []);

  function followHistory() {
    const body = agentDom.body;
    if (body.dataset.tab === "history" && ui.agentPinned) {
      body.scrollTop = body.scrollHeight;
    }
  }

  /**
   * @param {HTMLElement} body the scrolling body of the agent card.
   * @param {Array} panes [id, label, pane] of each tab, the first shown unless the browser remembers another.
   * @returns {HTMLElement} the tab bar: a pick shows its pane only, remembers it per browser, and puts History at its
   * newest entry and the others at their top; the dialog then takes the place its new height needs.
   */
  function agentTabs(body, panes) {
    const buttons = panes.map(([id, label]) => h("button", {type: "button", role: "tab", class: "chip agent-tab", "data-tab": id, on: {click: () => show(id)}}, label));
    function show(id) {
      body.dataset.tab = id;
      for (const [pane, button] of panes.map(([tab, , node], at) => [[tab, node], buttons[at]])) {
        pane[1].hidden = pane[0] !== id;
        button.setAttribute("aria-selected", String(pane[0] === id));
        button.setAttribute("aria-pressed", String(pane[0] === id));
      }
      keep(AGENT_TAB_KEY, id);
      ui.agentPinned = true;
      body.scrollTop = id === "history" ? body.scrollHeight : 0;
      placePopup();
    }
    const saved = stored(AGENT_TAB_KEY, "");
    show(panes.some(([id]) => id === saved) ? saved : panes[0][0]);
    return h("div", {class: "agent-tabs", role: "tablist", "aria-label": "Tasks, history or settings"}, buttons);
  }

  async function loadSubagents(key, holder, life, count) {
    if (!SESSION_ID.test(key)) {
      holder.replaceChildren(h("p", {class: "muted"}, "No session known."));
      return;
    }
    let data = null;
    try {
      const response = await fetch(`/api/subagents?session=${encodeURIComponent(key)}`, {cache: "no-store"});
      data = response.ok ? await response.json() : null;
    } catch {
      data = null;
    }
    if (!data) {
      holder.replaceChildren(h("p", {class: "muted"}, "Subagents unreadable."));
      return;
    }
    life.textContent = stamp(data);
    const rows = data.subagents.map((row) => ({...row, session: key})).sort((a, b) => a.started - b.started);
    count.replaceChildren(counter(rows.length));
    holder.replaceChildren(rows.length ? h("ul", {class: "mini"}, rows.map((row) => {
      const item = h("li", {},
        h("div", {class: "row"}, h("button", {type: "button", class: "linkish", title: "Show transcript in the stream", on: {click: () => focusSub(row.session, row.id)}}, `${row.type}: ${row.description}`), row.finished ? pill("finished", "neutral") : pill("running", "ok")),
        h("span", {class: "muted"}, `Depth ${row.depth} · `, when(row.started), stamp(row) ? ` · ${stamp(row)}` : ""));
      item.style.marginLeft = `${(row.depth - 1) * 18}px`;
      return item;
    })) : h("p", {class: "muted"}, "No subagents."));
    placePopup();
  }

  function message(to, text, upload, cls) {
    return radioSend({to, text, upload, cls, voice: ""});
  }

  /**
   * @param {string} who the agent's session id or name.
   * @param {Function} [anchor] gives the element the popover points at.
   * @param {Function} [closed] runs once the popover closes.
   * @param {boolean} [quiet] keeps the focus where it is, for a popover a hover opens.
   */
  function openAgent(who, anchor, closed, quiet) {
    const key = agentKey(who);
    if (HumanAgents.isPerson(key)) {
      openPerson(key, anchor, closed);
      return;
    }
    if (HumanAgents.isParticipant(key)) {
      openParticipant(key, anchor, closed);
      return;
    }
    const name = nameOf(key);
    const text = h("textarea", {"aria-label": `Message to ${name}`, placeholder: `Message to ${name} …`, "data-skills": "", "data-history": "message"});
    const button = h("button", {type: "submit", class: "btn primary small icon-only agent-send", ...named("Send", "Send: your passkey signs the message, verifiable with operator_message")}, icon("bi-send"));
    const classes = choice("to-one", TO_ONE, "post", CHANNEL_HINTS);
    const frame = micFrame(text, [classes]);
    const foot = frame.querySelector(":scope > .mic-foot");
    foot.classList.add("agent-foot");
    foot.append(button);
    const form = h("form", {class: "popup-form"}, frame);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!text.value.trim()) {
        return;
      }
      button.disabled = true;
      const sent = text.value;
      if (await message(name, mentionWire(text), "", picked(classes))) {
        text.value = unsent(text.value, sent);
        text.dispatchEvent(new Event("input", {bubbles: true}));
      }
      button.disabled = false;
    });
    const info = h("div", {});
    const subs = h("div", {}, h("p", {class: "muted"}, "Loading subagents …"));
    const subsCount = h("span", {});
    const log = h("div", {"aria-live": "polite"});
    const life = h("span", {class: "agent-born"});
    const night = h("span", {class: "agent-state"});
    const offices = h("div", {class: "agent-offices", role: "group"});
    const flowLine = h("p", {class: "muted agent-flow", "data-agent-flow": ""}, "Loading flow time …");
    const claimed = nightAgents().some(([sid]) => sid === key);
    const nightRow = h("details", {class: "menu agent-night", "data-agent": key},
      h("summary", {class: "btn small agent-chip", ...named("Status", `Status of ${name}: presence and day or night mode; open to drain, suspend or resume`)}, night, caret()),
      h("div", {class: "menu-box agent-menu", role: "group", "aria-label": "Day/Night"},
        claimed ? ACTIONS.slice(1).map(([id]) => actionButton(id, "btn small ghost", null, () => [key])) : h("p", {class: "muted"}, "Drain, suspend and resume reach the sessions of the night board only.")));
    const switches = agentSettings(key);
    const former = (people()[key] || {names: []}).names.filter((entry) => entry !== name);
    const before = document.activeElement;
    const body = h("div", {class: "popup-body agent-body", "data-item": `agent:${key}`});
    const tasksPane = h("div", {class: "agent-pane", "data-pane": "tasks"}, info, h("details", {class: "agent-fold"}, h("summary", {}, "Subagents", subsCount), subs));
    const historyPane = h("div", {class: "agent-pane", "data-pane": "history", hidden: true}, log);
    const linePane = agentLinePane(name);
    const tabs = agentTabs(body, [["tasks", "Tasks", tasksPane], ["history", "History", historyPane], ["settings", "Settings", linePane]]);
    body.append(tabs, tasksPane, historyPane, linePane);
    body.addEventListener("scroll", () => {
      ui.agentPinned = body.scrollTop + body.clientHeight >= body.scrollHeight - AGENT_FOLLOW_PX;
    });
    const band = h("div", {class: "agent-band"}, switches, iconBtn("bi-x-lg", "Close", "btn small ghost", closePopup));
    const faceBox = h("div", {class: "agent-cover-face"});
    const rank = agentRankRow(name);
    openPopup(name, [
      h("div", {class: "popup-head agent-cover", "--cover-face": `${COVER_FACE}px`}, band, faceBox,
        h("div", {class: "agent-name-row"}, h("h2", {class: "panel-title"}, name), nightRow),
        h("p", {class: "muted agent-sub"}, former.length ? `Agent · formerly ${former.join(", ")}` : "Agent", " ", life),
        rank.row, flowLine, offices),
      body,
      form,
    ], anchor, () => {
      agentDom = null;
      ui.agent = null;
      if (closed) {
        closed();
      }
    });
    ui.agent = key;
    ui.agentPinned = true;
    agentDom = {info, history: log, night, offices, body, nightRow, band, faceBox, faceKey: "", rank: rank.rank, steps: rank.steps, profile: rank.profile};
    paintAgentSettings(switches);
    drawAgent();
    loadSubagents(key, subs, life, subsCount);
    agentFlow(name, flowLine);
    if (quiet) {
      agentFocusBack(before);
    } else {
      text.focus();
    }
  }

  /**
   * @param {Element|null} before the element that had the focus before the popover opened: dialog.show() moves the
   * focus into the popover, so a hover-opened one hands it back, or drops it when the page had none.
   */
  function agentFocusBack(before) {
    if (before && before !== document.body && before.isConnected) {
      before.focus({preventScroll: true});
    } else if (popupDialog().contains(document.activeElement)) {
      document.activeElement.blur();
    }
  }

  function agentNames() {
    const names = new Set([...state.graph.nodes.filter((node) => node.kind === "session" || node.kind === "chair").map((node) => nameOf(node.id)), ...state.agent_order]);
    return [...names].sort((a, b) => a.localeCompare(b)).sort(byAgentOrder);
  }
