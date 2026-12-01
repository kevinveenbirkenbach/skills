  const USAGE_DELAY = 400;
  const USAGE_STEPS = {ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 10, PageDown: -10};
  const usageTenth = (value) => Math.round(value * 10) / 10;
  const usageClamp = (value) => Math.min(100, Math.max(0, value));
  let usageSaved = Promise.resolve();

  function forecastToggle() {
    const toggle = h("button", {type: "button", class: "btn small soft acc-switch", "data-forecast-toggle": "", "aria-pressed": String(settings.forecast),
      ...named("Auto forecast", "Auto forecast: mark the share each account reaches at its reset if the tokens of the last 24 hours keep their rate")}, icon("bi-graph-up-arrow"), h("span", {}, "Auto forecast"));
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
    const pick = (show, label, hint) => h("button", {type: "button", "data-usage-show": show, "aria-pressed": String(settings.accounts.show === show), title: hint, on: {click: async () => {
      if (settings.accounts.show !== show && (await saveSettings({...settings, accounts: {...settings.accounts, show}}))) {
        drawAccounts();
      }
    }}}, label);
    const root = h("div", {class: "segmented acc-show", role: "group", "aria-label": "Show used or remaining"},
      pick("used", "Used", "Used: each bar names the share and the tokens used since the reset"),
      pick("remaining", "Remaining", "Remaining: each bar names the share and the tokens left until the reset"));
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
    document.querySelector("header.top .tools").prepend(chip);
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
    const d = UsageBar.pace(row.bar.share, row.week);
    const text = UsageBar.paceText(row.bar.share, row.week);
    chip.style.setProperty("--pace", UsageBar.paceColor(d));
    chip.setAttribute("data-pace", UsageBar.paceName(d));
    chip.title = `${row.account.email}: ${text}; opens Resources at the Accounts panel`;
    chip.setAttribute("aria-label", `Active account ${row.account.email}, ${text}`);
    chip.replaceChildren(h("span", {class: "acc-chip-icon", title: "Active account"}, icon("bi-person-badge")), h("span", {class: "acc-chip-name"}, row.account.email.split("@")[0]),
      h("span", {class: "acc-chip-share"}, `${Math.round(row.bar.share)} %`));
  }

  function pollAccountChip() {
    if (settings.accounts.chip && !document.hidden && nowSeconds() - accountsView.at >= RATES.poll) {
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

  function forecastMark(row, now) {
    if (!settings.forecast || row.limit === null || row.limit <= 0) {
      return null;
    }
    const expected = UsageBar.forecast(row.limit, row.entry, row.bar.share, now, row.next);
    const hint = expected.full === null ? `${Math.round(expected.share)} % expected at the reset, ${dayTime(row.next)}` : `100 % at ${dayTime(expected.full)}`;
    const mark = h("span", {class: "acc-forecast", "data-forecast": expected.full === null ? "reset" : "full", title: hint});
    mark.style.setProperty("--forecast", `${usageClamp(expected.share)}%`);
    return mark;
  }

  /**
   * @param bar - the slider whose share waits to be stored.
   * @param id - the account's id.
   * @param share - the percent to store.
   * @param delay - milliseconds to wait for a further step; each step restarts it.
   * Holds the Accounts redraw until the newest calibration of the account is stored, then fetches the accounts again,
   * since the limit estimate of an account without a limit is derived from that calibration on the hub.
   */
  function calibrateLater(bar, id, share, delay) {
    const held = accountsView.held.get(id);
    if (held) {
      window.clearTimeout(held.timer);
    }
    const mark = {timer: 0};
    accountsView.held.set(id, mark);
    bar.setAttribute("data-pending", "");
    mark.timer = window.setTimeout(() => {
      usageSaved = usageSaved.then(async () => {
        const result = await sendJson(`/api/accounts/${id}/calibrate`, {share});
        if (result.ok && result.data) {
          accountsView.data.calibrations[id] = result.data;
        } else {
          toast("Usage: not calibrated", fail(result), false);
        }
        if (accountsView.held.get(id) === mark) {
          accountsView.held.delete(id);
          if (result.ok) {
            await fetchAccounts();
          } else {
            drawAccounts();
          }
        }
      });
    }, delay);
  }

  /**
   * @param row - an accountRows() row of a stored account.
   * @param now - epoch milliseconds.
   * @returns the usage bar: an ARIA slider whose fill shows the share in the colour of its pace against the elapsed
   * week, which a tick marks; dragging it or the arrows (1 %) and Page Up and Down (10 %) calibrate the share to what
   * the provider shows, also without a limit.
   */
  function usageBar(row, now) {
    const {account} = row;
    const mark = forecastMark(row, now);
    const tick = h("span", {class: "acc-week", "data-week": String(Math.round(row.week))});
    const bar = h("div", {class: "acc-bar", role: "slider", tabindex: "0", "data-usage": account.id, "aria-label": `Usage of ${account.email}`, "aria-valuemin": "0", "aria-valuemax": "100",
      ...(row.bar.calibrated ? {"data-calibrated": ""} : {})}, h("span", {class: "acc-fill"}), tick, mark, h("span", {class: "acc-handle"}));
    bar.style.setProperty("--week", `${row.week}%`);
    let share = row.bar.share;
    const show = (value) => {
      share = value;
      const d = UsageBar.pace(value, row.week);
      const pace = UsageBar.paceText(value, row.week);
      const of = row.limit === null ? "no limit yet" : `${Resources.compact(row.limit)} tokens${row.estimated ? " estimated" : ""}`;
      bar.style.setProperty("--share", `${usageClamp(value)}%`);
      bar.style.setProperty("--fill", UsageBar.paceColor(d));
      bar.setAttribute("data-pace", UsageBar.paceName(d));
      bar.title = pace;
      bar.setAttribute("aria-valuenow", String(usageTenth(usageClamp(value))));
      bar.setAttribute("aria-valuetext", `${usageTenth(value)} % of ${of}; ${pace}${mark ? `; ${mark.title}` : ""}`);
    };
    const pointed = (event) => {
      const box = bar.getBoundingClientRect();
      show(usageTenth(usageClamp((100 * (event.clientX - box.left)) / box.width)));
    };
    const release = () => {
      window.removeEventListener("pointermove", pointed);
      window.removeEventListener("pointerup", release);
      window.removeEventListener("pointercancel", release);
      bar.removeAttribute("data-dragging");
      calibrateLater(bar, account.id, share, 0);
    };
    bar.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) {
        return;
      }
      event.preventDefault();
      bar.focus({preventScroll: true});
      bar.setAttribute("data-dragging", "");
      accountsView.held.set(account.id, {timer: 0});
      pointed(event);
      window.addEventListener("pointermove", pointed);
      window.addEventListener("pointerup", release);
      window.addEventListener("pointercancel", release);
    });
    bar.addEventListener("keydown", (event) => {
      if (!(event.key in USAGE_STEPS)) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      show(usageTenth(usageClamp(usageClamp(share) + USAGE_STEPS[event.key])));
      calibrateLater(bar, account.id, share, USAGE_DELAY);
    });
    show(share);
    return bar;
  }
