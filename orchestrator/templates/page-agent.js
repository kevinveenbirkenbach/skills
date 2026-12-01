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
    agentDom.night.replaceChildren(pill(...(NIGHT[part] || [part, "neutral"])));
    agentDom.info.replaceChildren(
      ...[presenceMark(ui.agent, true)].filter(Boolean),
      h("p", {class: "muted"}, claims.length ? `Offices: ${claims.map((claim) => claim.office).join(", ")}` : "No office"),
      h("h3", {}, "Tasks", counter(tasks.length)),
      tasks.length ? h("ul", {class: "mini"}, tasks.map((task) => h("li", {},
        h("div", {class: "row"}, h("code", {}, task.task), status(task.status)),
        h("span", {}, dash(task.title)),
        h("span", {class: "roles"}, [task.worker ? "Worker" : "", task.letters ? `Roles ${task.letters}` : ""].filter(Boolean).join(" · "))))) : h("p", {class: "muted"}, "No open tasks."),
      h("h3", {}, "Claims", counter(claims.length)),
      claims.length ? h("ul", {class: "mini"}, claims.map((claim) => h("li", {},
        h("div", {class: "row"}, h("code", {}, claim.office), claim.beat === null ? null : h("span", {class: "muted"}, "Pulse ", when(claim.beat))),
        h("span", {}, dash(claim.work)),
        h("span", {class: "muted"}, `${dash(claim.runtime)} · since ${dash(claim.since)}`)))) : h("p", {class: "muted"}, "No claims."));
    const rows = history(ui.agent);
    agentDom.history.replaceChildren(rows.length
      ? h("div", {}, rows.map((row) => h("div", {class: `bubble ${row.mine ? "mine" : "theirs"}`}, h("span", {class: "muted"}, `${row.who} · `, when(row.ts)), mentionNodes(row.text), voiceReplay(row.voice), readerRow(row))))
      : h("p", {class: "muted"}, "No history in the chosen time range."));
    placePopup();
  }

  async function loadSubagents(key, holder, life) {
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
      if (await message(name, mentionWire(text), "", picked(classes))) {
        text.value = "";
        text.dispatchEvent(new Event("input", {bubbles: true}));
      }
      button.disabled = false;
    });
    const info = h("div", {});
    const subs = h("div", {}, h("p", {class: "muted"}, "Loading subagents …"));
    const log = h("div", {"aria-live": "polite"});
    const life = h("span", {class: "muted"});
    const night = h("span", {});
    const claimed = nightAgents().some(([sid]) => sid === key);
    const nightRow = h("div", {class: "actions agent-night", role: "group", "aria-label": "Day/Night"}, night, h("span", {class: "spacer"}),
      claimed ? ACTIONS.slice(1).map(([id]) => actionButton(id, "btn small", null, () => [key])) : null);
    const switches = agentSettings(key);
    const former = (people()[key] || {names: []}).names.filter((entry) => entry !== name);
    const before = document.activeElement;
    openPopup(name, [
      popupHead(face(name, true), name, h("span", {class: "muted"}, former.length ? `Agent · formerly ${former.join(", ")}` : "Agent"), " ", life),
      h("div", {class: "popup-body", "data-item": `agent:${key}`}, nightRow, switches, info, h("h3", {}, "Subagents"), subs, h("h3", {}, "History"), log),
      form,
    ], anchor, () => {
      agentDom = null;
      ui.agent = null;
      if (closed) {
        closed();
      }
    });
    ui.agent = key;
    agentDom = {info, history: log, night};
    paintAgentSettings(switches);
    drawAgent();
    loadSubagents(key, subs, life);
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
    return [...names].sort((a, b) => a.localeCompare(b));
  }
