  const usageTenth = (value) => Math.round(value * 10) / 10;
  const usageClamp = (value) => Math.min(100, Math.max(0, value));

  function forecastToggle() {
    const toggle = h("button", {type: "button", class: "btn small soft acc-switch", "data-forecast-toggle": "", "aria-pressed": String(settings.forecast),
      ...named("Auto forecast", "Auto forecast: mark the share each account reaches at its reset at the rate of its read values")}, icon("bi-graph-up-arrow"), h("span", {}, "Auto forecast"));
    toggle.addEventListener("click", async () => {
      if (await saveSettings({...settings, forecast: !settings.forecast})) {
        drawAccounts();
      }
    });
    accountsView.toggle = toggle;
    return toggle;
  }

  /**
   * @returns the Used | Remaining switch of the Accounts head; the hub settings keep the pick, the colour stays.
   */
  function usageShowSwitch() {
    const pick = (show, label, glyph, hint) => h("button", {type: "button", class: "icon-only", "data-usage-show": show, "aria-pressed": String(settings.accounts.show === show), "aria-label": label, "data-tip": hint, on: {click: async () => {
      if (settings.accounts.show !== show && (await saveSettings({...settings, accounts: {...settings.accounts, show}}))) {
        drawAccounts();
      }
    }}}, icon(glyph));
    const root = h("div", {class: "segmented acc-show", role: "group", "aria-label": "Show used or remaining"},
      pick("used", "Used", "bi-pie-chart", "Used: each bar names the share used since the reset, its tooltip the tokens"),
      pick("remaining", "Remaining", "bi-hourglass-split", "Remaining: each bar names the share left until the reset, its tooltip the tokens"));
    accountsView.show = root;
    return root;
  }

  function accountChipToggle() {
    const toggle = h("button", {type: "button", class: "btn small soft acc-switch", "data-account-chip-toggle": "", "aria-pressed": String(settings.accounts.chip),
      ...named("Header chip", "Header chip: show the active account and its used share in the pace colour in the top bar")}, icon("bi-person-badge"), h("span", {}, "Header chip"));
    toggle.addEventListener("click", async () => {
      if (await saveSettings({...settings, accounts: {...settings.accounts, chip: !settings.accounts.chip}})) {
        drawAccounts();
      }
    });
    accountsView.chipToggle = toggle;
    return toggle;
  }

  function drawAccountHead() {
    if (accountsView.toggle) {
      accountsView.toggle.setAttribute("aria-pressed", String(settings.forecast));
    }
    if (accountsView.chipToggle) {
      accountsView.chipToggle.setAttribute("aria-pressed", String(settings.accounts.chip));
    }
    for (const button of accountsView.show ? accountsView.show.children : []) {
      button.setAttribute("aria-pressed", String(button.getAttribute("data-usage-show") === settings.accounts.show));
    }
    for (const button of accountsView.viewSwitch ? accountsView.viewSwitch.children : []) {
      button.setAttribute("aria-pressed", String(button.getAttribute("data-acc-view") === settings.accounts.view));
    }
  }

  /**
   * @param data - /api/accounts, or null before the first answer.
   * @param now - epoch milliseconds.
   * @returns the accountRows() row of the account Claude Code logged in with, or null.
   */
  function activeAccountRow(data, now) {
    if (!data || !data.active) {
      return null;
    }
    return accountRows(data, now).find((row) => row.account && row.account.email === data.active) || null;
  }

  function accountChipBoot() {
    const chip = h("button", {type: "button", class: "acc-chip", id: "account-chip", hidden: true, title: "Active account", on: {click: openAccounts}});
    document.getElementById("rates").before(chip);
    accountsView.chip = chip;
  }

  function drawAccountChip() {
    const chip = accountsView.chip;
    if (!chip) {
      return;
    }
    const now = Date.now();
    const row = settings.accounts.chip ? activeAccountRow(accountsView.data, now) : null;
    chip.hidden = row === null;
    if (row === null) {
      return;
    }
    const known = row.use.share !== null;
    const d = UsageBar.pace(row.bar.share, row.week);
    const text = known ? `${UsageBar.paceText(row.bar.share, row.week)}, ${AccountUse.KINDS[row.use.kind]}` : AccountUse.KINDS[row.use.kind];
    const told = row.use.at === null ? text : `${text} ${ago(row.use.at)}`;
    chip.style.setProperty("--pace", known ? UsageBar.paceColor(d) : "var(--muted)");
    chip.setAttribute("data-pace", known ? UsageBar.paceName(d) : "none");
    chip.title = `${row.account.email}: ${told}; opens Resources at the Accounts panel`;
    chip.setAttribute("aria-label", `Active account ${row.account.email}, ${told}`);
    chip.replaceChildren(h("span", {class: "acc-chip-icon"}, icon("bi-person-badge")),
      h("span", {class: "acc-chip-share"}, known ? `${Math.round(row.bar.share)} %` : "–"));
  }

  const accountsShown = () => Boolean(accountsView.body) && accountsView.body.isConnected && !accountsView.body.closest("[hidden]");

  function pollAccountChip() {
    if ((settings.accounts.chip || accountsShown()) && !document.hidden && nowSeconds() - accountsView.at >= RATES.poll) {
      fetchAccounts();
    }
  }

  function openAccounts() {
    const view = ViewStore.get("resources");
    if (!view.panels.includes("accounts")) {
      pickPanel("accounts", true);
    }
    ViewStore.set("resources.current", "accounts");
    go("resources", null);
    window.setTimeout(() => {
      const panel = document.querySelector('[data-panel="resources-accounts"]');
      if (panel) {
        panel.scrollIntoView({block: "nearest"});
      }
    }, 0);
  }

  function dayTime(ms) {
    const at = new Date(ms);
    return momentText({day: at.getDay(), time: `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`});
  }

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns the mark of the share its forecast expects at the reset, null while Auto forecast is off or there is none.
   */
  function forecastMark(row) {
    const ahead = row.use.forecast;
    if (!settings.forecast || ahead === null) {
      return null;
    }
    const hint = ahead.full === null ? `${Math.round(ahead.share)} % expected at the reset, ${dayTime(row.next)}` : `100 % at ${dayTime(ahead.full * 1000)}`;
    const mark = h("span", {class: "acc-forecast", "data-forecast": ahead.full === null ? "reset" : "full", title: hint});
    mark.style.setProperty("--forecast", `${usageClamp(ahead.share)}%`);
    return mark;
  }

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns the usage bar: an ARIA meter whose fill shows the share in the colour of its pace against the elapsed
   * week, which a tick marks; no drag moves it (484).
   */
  function usageBar(row) {
    const {account, use} = row;
    const known = use.share !== null;
    const mark = forecastMark(row);
    const share = usageClamp(row.bar.share);
    const d = UsageBar.pace(row.bar.share, row.week);
    const pace = known ? UsageBar.paceText(row.bar.share, row.week) : AccountUse.KINDS[use.kind];
    const of = row.limit === null ? "the week" : `${Resources.compact(row.limit)} tokens${row.estimated ? " estimated" : ""}`;
    const bar = h("div", {class: "acc-bar", role: "meter", "data-usage": account.id, "aria-label": `Usage of ${account.email}`, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(usageTenth(share)),
      "aria-valuetext": known ? `${usageTenth(row.bar.share)} % of ${of}; ${pace}${mark ? `; ${mark.title}` : ""}` : pace, "data-pace": known ? UsageBar.paceName(d) : "none", title: `${pace}${usageTokens(row)}`},
      h("span", {class: "acc-fill"}), h("span", {class: "acc-week", "data-week": String(Math.round(row.week))}), mark);
    bar.style.setProperty("--week", `${row.week}%`);
    bar.style.setProperty("--share", `${share}%`);
    bar.style.setProperty("--fill", UsageBar.paceColor(d));
    return bar;
  }
