  let redirectsTold = "";
  const SETTINGS_TABS = [["general", "General"], ["controls", "Controls"]];

  function adoptSettings(next) {
    const before = settings.channels;
    settings = next;
    settingsSig = JSON.stringify(next);
    if (space.edits === space.saved) {
      space.views = {graph: {...next.space.graph}, sky: {...next.space.sky}};
      space.glides = {graph: null, sky: null};
      refresh3d();
    }
    sky.mode = "";
    drawSky();
    syncMusic();
    syncRadio();
    drawNotify();
    drawAgentSettings();
    drawLog();
    musicButton();
    drawRadioSet();
    syncBubbles();
    syncChannels(before);
    drawRates();
    drawAccounts();
  }

  /**
   * @param {Object} next the settings this save sends.
   * @param {Object} saved the saved settings the page shows.
   * @returns {Array<Object>} the items view.signed_changes() builds for this save: the station origins with the new
   * urls, the speech threshold, the desktop popups, the SSO settings, the routing setting, the subagent WIP limit,
   * the task boards and the never-diff list (diffs.never), each only when it changed, and the days a card page stays when fewer (477).
   */
  function savedChanges(next, saved) {
    const differs = (one, two) => {
      try {
        return canonical(one) !== canonical(two);
      } catch {
        return true;
      }
    };
    const originOf = (url) => {
      try {
        return new URL(url).origin;
      } catch {
        return url;
      }
    };
    const known = new Set(saved.streams.map((stream) => stream.url));
    const urls = SignItems.pySorted([...new Set(next.streams.map((stream) => stream.url))].filter((url) => !known.has(url)));
    const origins = SignItems.pySorted([...new Set(next.streams.map((stream) => originOf(stream.url)))]);
    return [
      ...(urls.length ? [SignItems.items.streams(origins, urls)] : []),
      ...(next.speech.threshold !== saved.speech.threshold ? [SignItems.items.threshold(next.speech.threshold)] : []),
      ...(differs(next.popups, saved.popups) ? [SignItems.items.popups(next.popups)] : []),
      ...(differs(next.sso, saved.sso) ? [SignItems.items.sso(next.sso)] : []),
      ...(differs(next.routing, saved.routing) ? [SignItems.items.routing(next.routing)] : []),
      ...(differs(next.wip, saved.wip) ? [SignItems.items.wip(next.wip)] : []),
      ...(differs(next.task_boards, saved.task_boards) ? [SignItems.items.boards(next.task_boards)] : []),
      ...(differs((next.diffs || {}).never, (saved.diffs || {}).never) ? [SignItems.items.never(next.diffs.never)] : []),
      ...(next.pages && saved.pages && next.pages.days < saved.pages.days ? [SignItems.items.pages(next.pages)] : []),
    ];
  }

  /**
   * @param {Object} next the whole settings to save, built on the settings the page shows, which go along as base.
   * @returns {Promise<boolean|null>} true once saved; null when the hub answers 409 since the settings changed after
   * the page loaded them: the page drops its staged sky views, shows the reason and loads the settings in force
   * (limitsReplaced()), and the caller drops what it staged; false for any other refusal, which keeps it.
   */
  async function saveSettings(next) {
    const base = settings;
    let replaced = false;
    const stale = (result) => limitsReplaced(result, "Settings", () => {
      replaced = true;
      space.saved = space.edits;
      load();
    });
    const signed = await signedProof("/api/settings/sign", {...next, base}, "Settings", stale, savedChanges(next, base));
    if (!signed) {
      return replaced ? null : false;
    }
    const result = await sendJson("/api/settings", {...next, base, proof: signed.proof});
    if (!result.ok || !result.data) {
      if (!stale(result)) {
        toast("Settings not saved", [`${result.status} ${result.text}`.trim()], false);
      }
      return replaced ? null : false;
    }
    const {settings: saved, problems} = result.data;
    const unresolved = problems.join("\n");
    if (unresolved && unresolved !== redirectsTold) {
      toast("Redirect not resolved", [...problems, "These stations load only from their own address for now; saving after ten minutes tries again."], false);
    }
    redirectsTold = unresolved;
    const fresh = [...new Set(saved.streams.flatMap((stream) => Ambience.stationOrigins(stream)))].filter((origin) => !pageMedia.has(origin));
    adoptSettings(saved);
    if (fresh.length) {
      toast("New station", ["The page reloads so the browser may play it. If the browser then blocks playback, a click starts the station.", `New for this page: ${fresh.join(", ")}`], true);
      window.setTimeout(() => window.location.reload(), 1500);
    }
    return true;
  }

  function streamRow(stream, rows, list) {
    const field = (attrs) => h("input", {class: "field", required: true, "data-history": "station", ...attrs});
    const name = field({type: "text", value: stream.name, placeholder: "Station name", maxlength: 120});
    const url = field({type: "url", value: stream.url, placeholder: "https://…"});
    const from = field({type: "time", value: stream.from});
    const to = field({type: "time", value: stream.to === "24:00" ? "00:00" : stream.to});
    const on = h("input", {type: "checkbox", checked: stream.on});
    const days = WEEKDAYS.map((label, index) => h("input", {type: "checkbox", checked: stream.days.includes(index), "aria-label": label}));
    const entry = {read: () => ({
      name: name.value.trim(),
      url: url.value.trim(),
      from: from.value,
      to: to.value === "00:00" && stream.to === "24:00" ? "24:00" : to.value,
      days: days.flatMap((box, index) => (box.checked ? [index] : [])),
      on: on.checked,
      via: stream.via,
    })};
    entry.row = h("div", {class: "stream-row"},
      h("div", {class: "grid"}, h("label", {}, "Name", name), h("label", {}, "Stream URL", url), h("label", {}, "from", from), h("label", {}, "to", to)),
      h("div", {class: "days"}, days.map((box, index) => h("label", {class: "check"}, box, WEEKDAYS[index])), h("label", {class: "check"}, on, "active"), h("span", {class: "spacer"}),
        btn("Remove", "btn small danger", () => {
          rows.splice(rows.indexOf(entry), 1);
          vanish(entry.row);
        })));
    rows.push(entry);
    list.append(entry.row);
  }

  /**
   * @returns {HTMLElement} the per-browser switch that keeps every animation on although the browser asks for reduced
   * motion; its label names what the browser reports, and while the browser asks, the steps that turn the wish off.
   */
  function motionToggle() {
    const box = h("input", {type: "checkbox", class: "motion-always", checked: stored(STORE.motion, "system") === "always"});
    const state = h("span", {class: "muted motion-state"});
    const steps = h("ul", {class: "muted motion-steps"}, MOTION_STEPS.map((line) => h("li", {}, line)));
    const tell = () => {
      state.textContent = systemCalm.matches ? (calm.matches ? "your browser asks for reduced motion: animations off" : "your browser asks for reduced motion: overridden here") : "your browser allows motion";
      steps.hidden = !systemCalm.matches;
    };
    box.addEventListener("change", () => {
      keep(STORE.motion, box.checked ? "always" : "system");
      syncCalm();
      tell();
    });
    tell();
    return h("div", {class: "motion-toggle"}, h("label", {class: "check"}, box, "Animations always on", state), steps);
  }

  function motionHint() {
    if (!calm.matches || stored(STORE.motionHint, false)) {
      return;
    }
    keep(STORE.motionHint, true);
    toast("Animations are off: your browser asks for reduced motion", MOTION_STEPS, false);
  }

  function ambience() {
    const tool = (id, name, label, title, run) => h("button", {type: "button", id, class: "btn small icon-only", ...named(label, title), on: {click: run}}, icon(name));
    const section = h("section", {}, h("h3", {}, "Ambience"), h("div", {class: "toolbar"},
      tool("sky-look", "bi-stars", "Sky", "Look at the sky: dragging turns the view (key h)", () => {
        closeSheet();
        skyLook(true);
      }),
      tool("music-toggle", "bi-music-note-beamed", "Music", "Music: generative music on or off", toggleMusic),
      tool("leitstand", "bi-display", "Control room", "Control room: full screen with large type", toggleLeitstand),
      tool("notify", "bi-bell", "Notifications", "Notifications: allow the browser's desktop notifications", askNotify),
      motionToggle()));
    window.setTimeout(() => {
      musicButton();
      notifyLabel();
    }, 0);
    return section;
  }

  function stationsSheet() {
    const list = h("div", {class: "mini"});
    const rows = [];
    settings.streams.forEach((stream) => streamRow(stream, rows, list));
    const form = h("form", {class: "settings", "aria-label": "Stations"},
      h("section", {}, h("h3", {}, "Internet radio"), h("p", {class: "muted"}, "Internet radio at fixed times with a 3 s fade in and out; the music pauses meanwhile. A new station plays around the clock until you change its times; in the radio panel you start and stop it by hand. The page may load sound only from these addresses; your passkey signs a new address. If a signed station redirects, the server resolves the redirect when you save a new station or a changed address and releases its target; the note after saving names it."),
        list, h("div", {}, btn("+ Station", "btn small soft", () => streamRow({name: "", url: "", from: "00:00", to: "24:00", days: [0, 1, 2, 3, 4, 5, 6], on: true, via: []}, rows, list)))),
      h("div", {class: "sheet-foot"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), h("button", {type: "submit", class: "btn primary"}, "Save")));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      context();
      if (await saveSettings({...settings, space: savedSpace(), streams: rows.map((entry) => entry.read())})) {
        closeSheet();
        toast("Stations saved", [], true);
      }
    });
    openSheet("Stations", [form], false);
  }

  /**
   * @param {HTMLFormElement} form a settings form whose submit signs and saves change() over the stored settings.
   * @param {Function} change () => the keys the form sets.
   * @param {string} words the toast after saving.
   * @param {boolean} sheet whether the form sits in the sheet, which closes after saving.
   */
  function savesSettings(form, change, words, sheet) {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      context();
      if (await saveSettings({...settings, space: savedSpace(), ...change()})) {
        if (sheet) {
          closeSheet();
        }
        toast(words, [], true);
      }
    });
  }

  /**
   * @returns {HTMLElement} the hub's own rules on the Rules page (167): the undo window, the Claude dialog wait, the
   * days a card page stays (477) and the code review's line limit, saved with one signature.
   */
  function hubRulesForm() {
    const undo = undoDial(settings.undo, "Undo window in seconds");
    const hookWait = h("input", {class: "field hook-wait", type: "number", min: 1, max: 60, step: 1, value: settings.hook.wait, required: true, "aria-label": "Hook wait in minutes"});
    const pageDays = h("input", {class: "field page-days", type: "number", min: 1, max: 3650, step: 1, value: settings.pages.days, required: true, "aria-label": "Days a card page stays"});
    const review = reviewModels(settings.review);
    const issuer = h("input", {class: "field sso-issuer", type: "url", value: settings.sso.issuer, placeholder: "https://auth.example/realms/name", autocomplete: "off", "aria-label": "SSO issuer URL", "data-no-history": "an SSO setting is typed once"});
    const client = h("input", {class: "field sso-client", type: "text", value: settings.sso.client_id, maxlength: 200, autocomplete: "off", "aria-label": "SSO client id", "data-no-history": "an SSO setting is typed once"});
    const scopes = h("input", {class: "field sso-scopes", type: "text", value: settings.sso.scopes.join(" "), required: true, autocomplete: "off", "aria-label": "SSO scopes", "data-no-history": "an SSO setting is typed once"});
    const form = pagedBlocks("rules/dialogs", h("form", {class: "settings hub-rules", "aria-label": "Hub rules"}), [
      h("section", {class: "undo-window"}, h("h3", {}, "Undo window"), h("p", {class: "muted"}, "Seconds between a passkey signature and the moment it takes effect, to undo it; 0 takes effect at once. Drag the hand, click a tick, or use the arrows (1 s) and Page Up / Down (5 s)."), undo.root),
      h("section", {class: "hook-wait-section"}, h("h3", {}, "Claude dialogs"), h("p", {class: "muted"}, "Minutes the permission hook waits for your answer here while Claude shows the same dialog, 1 to 60; whichever side answers first wins, and an answer in Claude closes the card at once. After the wait the card reads \"open in Claude\" until Claude answers it. Takes effect after make orchestrator-hook and a restart of the Claude sessions."),
        h("label", {}, "Hook wait in minutes", hookWait)),
      h("section", {class: "page-days-section"}, h("h3", {}, "Card pages"), h("p", {class: "muted"}, "Days the page, the diff and the pictures of an answered card stay after the answer. The hub removes older ones itself once a day; question, answer and signature stay for ever, and a card still on the deck keeps them all. Fewer days need your passkey."),
        h("label", {}, "Days a card page stays", pageDays)),
      review.root,
      h("section", {class: "sso-section"}, h("h3", {}, "Sign-in (SSO)"), h("p", {class: "muted"}, "The OIDC issuer and public client the hub signs browsers in with, PKCE and no secret; the passkey signs every change here. Register the redirect URI below at the issuer. Once a principal holds an SSO identity (Agents page, identity SSO issuer|subject, as the first sign-in names it), every browser signs in first. Both fields empty switches SSO off."),
        h("div", {class: "grid"}, h("label", {}, "Issuer", issuer), h("label", {}, "Client id", client), h("label", {}, "Scopes", scopes)),
        h("p", {class: "muted"}, `Redirect URI: http://localhost:${window.location.port}/api/sso/callback`)),
    ], [h("div", {class: "sheet-foot"}, h("span", {class: "spacer"}), h("button", {type: "submit", class: "btn primary icon-only", "aria-label": "Save", "data-tip": "Save the hub rules"}, icon("bi-floppy")))]);
    const sso = () => ({issuer: issuer.value.trim(), client_id: client.value.trim(), scopes: scopes.value.split(/\s+/).filter(Boolean)});
    savesSettings(form, () => ({undo: undo.value(), hook: {wait: Number(hookWait.value)}, pages: {days: Number(pageDays.value)}, review: review.value(), sso: sso()}), "Hub rules saved", false);
    return form;
  }

  function skySheet() {
    const number = (value, min, max, label) => h("input", {class: "field", type: "number", min, max, step: "any", value, required: true, "aria-label": label});
    const latitude = number(settings.latitude, -90, 90, "Latitude");
    const longitude = number(settings.longitude, -180, 180, "Longitude");
    const theme = h("select", {class: "field"}, THEME_CHOICES.map(([id, label]) => h("option", {value: id, selected: settings.theme === id}, label)));
    const colors = Object.fromEntries(COLOR_FIELDS.map(([id]) => [id, h("input", {type: "color", value: settings.colors[id]})]));
    const custom = h("div", {class: "grid"}, COLOR_FIELDS.map(([id, label]) => h("label", {}, label, colors[id])));
    const verdict = h("p", {class: "muted", "aria-live": "polite"});
    const judge = () => {
      custom.hidden = theme.value !== "custom";
      verdict.hidden = theme.value !== "custom";
      const panel = Ambience.THEMES[Ambience.modeOf(colors.top.value, colors.bottom.value)].panel;
      const ratio = Ambience.contrast(Ambience.hex(colors.accent.value), Ambience.hex(panel));
      verdict.textContent = `Accent on surfaces: contrast ${ratio.toFixed(1)} : 1${ratio < 3 ? "; too weak, pick a stronger accent" : ""}`;
    };
    theme.addEventListener("change", judge);
    Object.values(colors).forEach((input) => input.addEventListener("input", judge));
    judge();
    const form = h("form", {class: "settings sky-settings", "aria-label": "Sky"},
      h("section", {}, h("h3", {}, "Location"), h("p", {class: "muted"}, "Sun, moon and stars stand where you see them from here, looking south; under 🔭 Sky (key h) you turn the view. Decimal degrees, north and east positive."),
        h("div", {class: "grid"}, h("label", {}, "Latitude", latitude), h("label", {}, "Longitude", longitude))),
      h("section", {}, h("h3", {}, "Appearance"), h("label", {}, "Colors", theme), custom, verdict),
      h("div", {class: "sheet-foot"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), h("button", {type: "submit", class: "btn primary"}, "Save")));
    savesSettings(form, () => ({latitude: Number(latitude.value), longitude: Number(longitude.value), theme: theme.value, colors: Object.fromEntries(COLOR_FIELDS.map(([id]) => [id, colors[id].value]))}), "Sky saved", true);
    openSheet("Sky", [form], false);
  }

  /**
   * @returns {HTMLElement} the agent mode section (283): one button per mode adds a CLI-only operator row that runs
   * make mode-setup MODE=<mode>, the same kvb-mode setup as the make target, released with your signature in Match.
   */
  function agentModeSection() {
    const setupButton = (mode, glyph, words) => h("button", {type: "button", class: "btn small soft", "data-mode-setup": mode, "aria-label": `Set agents up as ${mode}`, "data-tip": words, on: {click: () => connectRow(`mode-${mode}`)}}, icon(glyph), h("span", {}, `Set up ${mode}`));
    return h("section", {class: "agent-mode-section"}, h("h3", {}, "Agent mode"),
      h("p", {class: "muted"}, "Guarded agents run in the sandbox, free agents without it. Each button adds an operator row that runs kvb-mode setup for every skill's configure step, then its check; you run it in your terminal and restart the sessions after."),
      h("div", {class: "toolbar"},
        setupButton("guarded", "bi-shield-check", "Adds a CLI row: make mode-setup MODE=guarded"),
        setupButton("free", "bi-shield-slash", "Adds a CLI row: make mode-setup MODE=free")));
  }

  /**
   * @param {string|Event} [tab] the tab to show: general, or controls for Controls (requirement 344); anything else,
   * such as the click event of the header button, shows general.
   */
  function settingsSheet(tab) {
    const shown = SETTINGS_TABS.some(([id]) => id === tab) ? tab : "general";
    const tabs = h("div", {class: "settings-tabs", role: "tablist", "aria-label": "Settings"}, SETTINGS_TABS.map(([id, label]) => h("button", {type: "button", role: "tab", class: "btn small ghost settings-tab", "data-tab": id, "aria-selected": String(id === shown), on: {click: () => settingsSheet(id)}}, label)));
    if (shown === "controls") {
      openSheet("Settings and ambience", [tabs, h("div", {role: "tabpanel", "data-tab": "controls"}, steerPane())], true);
      return;
    }
    const form = h("form", {class: "settings"}, ambience(), passkeySection(), agentModeSection(),
      h("div", {class: "sheet-foot"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet)));
    form.addEventListener("submit", (event) => event.preventDefault());
    openSheet("Settings and ambience", [tabs, h("div", {role: "tabpanel", "data-tab": "general"}, form)], false);
  }
