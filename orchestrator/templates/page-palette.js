  /**
   * @returns {Array<object>} the Sky section of the right-click menu (167): look at the sky, one ticked item per color
   * theme, and the sheet with the location and the custom colors.
   */
  function skyItems() {
    return [
      {label: space.look ? "Leave the sky" : "Look at the sky", hint: "Ambience", key: "sky", scope: "sky", run: () => skyLook(!space.look)},
      ...THEME_CHOICES.map(([id, label]) => ({label: `Colors: ${label}`, hint: "Sky", scope: "sky", radio: true, checked: () => settings.theme === id, run: () => {
        context();
        saveSettings({...settings, space: savedSpace(), theme: id});
      }})),
      {label: "Location and colors …", hint: "Sky: where the sun, moon and stars stand, and the custom colors", scope: "sky", group: "navigate", run: () => skySheet()},
    ];
  }

  /**
   * @returns every command: {label, hint, run, scope, face, id, key}; key is the id of its Shortcuts.TABLE entry; scope is "general", "sky", a tab id of Nav.TABS, or an element
   * kind of CTX_KINDS, which the item carries with the id of the one element it belongs to, such as an agent key.
   */
  function paletteItems() {
    return [
      ...Nav.TABS.flatMap(([id, label]) => [{label: `View: ${label}`, hint: Nav.hashOf(id, null), key: Shortcuts.goOf(id), scope: "general", group: "navigate", run: () => go(id, null)},
        ...Nav.subViews(id).map((entry) => ({label: `${label}: ${entry.label}`, hint: entry.route, scope: id, run: () => openSubView(id, entry)}))]),
      ...userViews.map((view) => ({label: `Stream: ${view.name}`, hint: "saved view", scope: "stream", run: () => useSaved(view)})),
      ...agentNames().map((name) => ({label: name, hint: "Agent", face: name, scope: "agent", id: agentKey(name), run: () => openAgent(name)})),
      {label: "Radio …", hint: "Post, Call, Newsletter, Broadcast, Pan-Pan, Security, Mayday; the gear holds tones and read aloud", key: "radio", scope: "general", group: "navigate", run: openRadio},
      {label: radioSet.mode === "silence" ? "Unmute radio" : "Mute radio", hint: "Silence mode, kept in this browser; MAYDAY, PAN-PAN and Sécurité still sound", key: "radio-mute", scope: "general", run: toggleMute},
      ...ACTIONS.map(([id, label]) => ({label, hint: id === "clear-mayday" ? "Mayday" : "Day/Night", scope: "general", group: id === "resume" ? "object" : "danger", run: () => confirmAct(id, [])})),
      {label: "Priority …", hint: "agent order in the hierarchy", scope: "agents", group: "navigate", run: openAgentOrder},
      {label: "Controls …", hint: "tools, rules, groups and schedules", scope: "rules", group: "navigate", run: () => go("rules", null)},
      {label: "Schedules …", hint: "switch off or retime every timer, reminder and Claude task", key: "go-schedules", scope: "rules", group: "navigate", run: () => go("rules", "schedules")},
      {label: "Settings …", hint: "Ambience tools and the passkey", key: "settings", scope: "general", group: "navigate", run: settingsSheet},
      {label: settings.music.on ? "Music off" : "Music on", hint: "Ambience", scope: "general", run: toggleMusic},
      ...skyItems(),
      {label: "Toggle control room", hint: "Ambience", scope: "general", run: toggleLeitstand},
      {label: "Enable notifications", hint: "Ambience", scope: "general", run: askNotify},
      {label: "Keyboard shortcuts", hint: "every key, grouped by page", key: "help", scope: "general", group: "navigate", run: helpSheet},
    ];
  }

  function drawPalette() {
    if (palette.plan) {
      return;
    }
    const raw = palette.input.value.trim();
    const q = raw.toLowerCase();
    const items = paletteItems().filter((item) => !q || item.label.toLowerCase().includes(q) || item.hint.toLowerCase().includes(q));
    if (raw) {
      items.push(state.llm
        ? {label: `AI command: “${raw}”`, hint: "Tab", keep: true, run: () => askModel(raw)}
        : {label: "AI command is off", hint: "set KVB_ORCHESTRATOR_LLM_URL and KVB_ORCHESTRATOR_LLM_MODEL in orchestrator/.env", keep: true, run: () => toast("AI command is off", ["Set KVB_ORCHESTRATOR_LLM_URL, KVB_ORCHESTRATOR_LLM_MODEL and KVB_ORCHESTRATOR_LLM_KEY_FILE in orchestrator/.env and reinstall."], false)});
    }
    palette.items = items;
    palette.index = Math.min(palette.index, Math.max(items.length - 1, 0));
    palette.list.replaceChildren(...items.map((item, index) => h("li", {role: "option", "aria-selected": String(index === palette.index), on: {
      click: () => runPalette(index),
      mousemove: () => {
        if (palette.index !== index) {
          palette.index = index;
          drawPalette();
        }
      },
    }}, h("span", {class: item.face ? "who" : null}, item.face ? ringedFace(item.face, false) : null, item.label), h("span", {class: "muted"}, item.hint), item.key ? h("kbd", {class: "ctx-key"}, Shortcuts.shown(item.key)) : null)));
    const current = palette.list.children[palette.index];
    if (current) {
      current.scrollIntoView({block: "nearest"});
    }
  }

  function runPalette(index) {
    const item = palette.items[index];
    if (!item) {
      return;
    }
    if (!item.keep) {
      closePalette();
    }
    item.run();
  }

  async function askModel(text) {
    palette.plan = {actions: [], rejected: [], busy: true};
    palette.list.replaceChildren(h("li", {}, h("span", {class: "muted"}, "Asking the model … (only the command, ids and titles leave the hub)")));
    const result = await sendJson("/api/nl", {text});
    if (!palette.plan) {
      return;
    }
    if (!result.ok || !result.data) {
      palette.plan = null;
      palette.list.replaceChildren(h("li", {}, h("span", {}, `AI command failed: ${result.status} ${result.text}`.trim())));
      return;
    }
    palette.plan = {...result.data, shown: new Map([...state.inbox, ...(state.lapsed || [])].map((item) => [keyOf(item), item]))};
    const actions = result.data.actions.map((action) => h("pre", {}, action.summary));
    const rejected = result.data.rejected.map((entry) => h("p", {class: "muted"}, `discarded: ${entry.reason} · ${entry.action}`));
    palette.list.replaceChildren(h("li", {class: "palette-plan"},
      actions.length ? actions : h("p", {class: "muted"}, "The model proposed no valid action."),
      rejected,
      h("p", {class: "muted"}, actions.length ? "Enter runs exactly these actions · Esc cancels" : "Esc closes")));
  }

  /**
   * @param {Object} plan the model's plan as shown: actions, and shown, the inbox requests by key when it was shown.
   * Runs every action; the first approve, reject or choose opens the grant sheet (bulk()) over the shown requests it
   * names, which renders and signs them, never the plan's summary; a later one is left to a new command.
   */
  async function executePlan(plan) {
    let sheet = false;
    for (const action of plan.actions) {
      const args = action.args;
      if (action.name === "approve" || action.name === "reject" || action.name === "choose") {
        if (sheet) {
          toast(`Not opened: ${action.summary.split("\n")[0]}`, ["One grant sheet per command: give this one again."], false);
          continue;
        }
        sheet = true;
        const keys = new Set(args.items.map(keyOf));
        const picked = new Map(args.items.filter((entry) => entry.label).map((entry) => [keyOf(entry), entry.label]));
        bulk([...plan.shown.values()].filter((item) => keys.has(keyOf(item))), action.name === "reject" ? "Deny (AI command)" : "Grant (AI command)", action.name === "reject", picked);
      } else if (action.name === "snooze" || action.name === "pin") {
        for (const key of args.keys) {
          const item = state.inbox.find((entry) => entry.kind === key.kind && entry.id === key.id);
          if (item) {
            await mark(item, action.name === "snooze" ? nowSeconds() + args.hours * 3600 : item.until, action.name === "pin" ? true : item.pinned);
          }
        }
      } else if (action.name === "view") {
        useView(args.name);
      } else if (action.name === "open") {
        go(args.view, null);
      } else if (action.name === "message") {
        await message(args.to, args.text, "", "post");
      } else if (action.name === "filter") {
        filter.q = args.q;
        if (ui.screen === "stream" && stream.dom) {
          stream.dom.search.value = args.q;
          refilter();
        } else {
          go("stream", null);
        }
      }
    }
  }

  function openPalette() {
    const box = document.getElementById("palette");
    palette.input = h("input", {"data-no-history": "command palette: the arrows move its own result list", type: "text", placeholder: "View, agent, action, or a command in words …", "aria-label": "Command", role: "combobox", "aria-expanded": "true"});
    palette.list = h("ul", {class: "palette-list", role: "listbox"});
    palette.index = 0;
    palette.plan = null;
    palette.input.addEventListener("input", () => {
      palette.index = 0;
      palette.plan = null;
      drawPalette();
    });
    palette.input.addEventListener("keydown", (event) => {
      if (palette.plan && event.key === "Enter") {
        event.preventDefault();
        const plan = palette.plan;
        if (!plan.busy && plan.actions.length) {
          closePalette();
          executePlan(plan);
        }
      } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const size = Math.max(palette.items.length, 1);
        palette.index = (palette.index + (event.key === "ArrowDown" ? 1 : size - 1)) % size;
        drawPalette();
      } else if (event.key === "Tab" && palette.input.value.trim() && !palette.plan) {
        event.preventDefault();
        palette.index = palette.items.length - 1;
        runPalette(palette.index);
      } else if (event.key === "Enter") {
        event.preventDefault();
        runPalette(palette.index);
      }
    });
    box.replaceChildren(h("div", {class: "palette-box", role: "dialog", "aria-label": "Commands"}, h("div", {class: "palette-row"}, micFrame(palette.input, [])), palette.list));
    box.hidden = false;
    drawPalette();
    palette.input.focus();
  }

  function closePalette() {
    const box = document.getElementById("palette");
    if (!box.hidden) {
      fadeShut(box);
    }
    palette.plan = null;
  }
