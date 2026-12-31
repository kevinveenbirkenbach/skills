  const CAL_DATE = new Intl.DateTimeFormat(undefined, {weekday: "short", month: "short", day: "numeric"});
  const CAL_MONTH = new Intl.DateTimeFormat(undefined, {month: "short", year: "numeric"});
  const accountDate = (ms) => CAL_DATE.format(new Date(ms));

  /**
   * @returns the Table | Calendar switch of the Accounts head; the hub settings keep the pick.
   */
  function accountViewSwitch() {
    const pick = (view, label, glyph, hint) => h("button", {type: "button", class: "icon-only", "data-acc-view": view, "aria-pressed": String(settings.accounts.view === view), "aria-label": label, "data-tip": hint, on: {click: async () => {
      if (settings.accounts.view !== view && (await saveSettings({...settings, accounts: {...settings.accounts, view}}))) {
        drawAccounts();
      }
    }}}, icon(glyph));
    const root = h("div", {class: "segmented acc-show acc-view", role: "group", "aria-label": "Table or calendar"},
      pick("table", "Table", "bi-table", "Table: every account with its cells to edit in place"),
      pick("calendar", "Calendar", "bi-calendar-range", "Calendar: one timeline row per active account with its weekly cycles, resubscribe date and end"));
    accountsView.viewSwitch = root;
    return root;
  }

  const SPAN_DEFAULT = AccountCalendar.SPAN_LABELS[0][0];

  /**
   * @returns the Range items of the Accounts funnel while the calendar shows (requirement 185): one per span, the
   * default a switch, so the badge counts 1 only while another span is picked; each hint names its months.
   */
  function accountSpanItems() {
    if (settings.accounts.view !== "calendar") {
      return [];
    }
    const span = settings.accounts.span;
    return AccountCalendar.SPAN_LABELS.map(([value, label]) => ({id: `span-${value}`, label, group: "Range", on: span === value, fallback: value === SPAN_DEFAULT,
      switch: value === SPAN_DEFAULT, hint: `${label}: ${AccountCalendar.SPANS[value]} months from a week ago`}));
  }

  async function pickAccountSpan(id, on) {
    const value = on ? id.replace(/^span-/, "") : SPAN_DEFAULT;
    if (settings.accounts.span !== value && (await saveSettings({...settings, accounts: {...settings.accounts, span: value}}))) {
      drawAccounts();
      drawHome();
    }
  }
  Funnel.section(ACCOUNT_PAGE, {kind: "show", id: "span", name: "Accounts", items: accountSpanItems, onChange: pickAccountSpan});

  /**
   * @param node - an element of the calendar.
   * @param box - AccountCalendar.frame() of the calendar.
   * @param from - epoch milliseconds of its left edge.
   * @param to - epoch milliseconds of its right edge, or null for a point.
   * @returns node, placed through the custom properties --x and --w in percent of the track.
   */
  function calendarPlace(node, box, from, to) {
    node.style.setProperty("--x", `${AccountCalendar.place(box, from)}%`);
    if (to !== null) {
      node.style.setProperty("--w", `${AccountCalendar.place(box, to) - AccountCalendar.place(box, from)}%`);
    }
    return node;
  }

  function calendarTicks(box) {
    const at = new Date(box.from);
    at.setDate(1);
    at.setMonth(at.getMonth() + 1);
    const ticks = [];
    while (at.getTime() < box.to) {
      ticks.push(calendarPlace(h("span", {class: "cal-tick", "data-tick": String(at.getTime())}, CAL_MONTH.format(at)), box, at.getTime(), null));
      at.setMonth(at.getMonth() + 1);
    }
    return ticks;
  }

  /**
   * @param row - an accountRows() row of an account that is not inactive.
   * @param active - the email of the account Claude Code logged in with, or null.
   * @param box - AccountCalendar.frame() of the calendar.
   * @param now - epoch milliseconds.
   * @returns the timeline row: one segment per weekly cycle in its pace colour or neutral, the ⟳ 📅 ↻ ⛔ marks and
   * the today line; the current account's row in the blue of the table's active row.
   */
  function calendarRow(row, active, box, now) {
    const {account} = row;
    const isActive = account.email === active;
    const segments = AccountCalendar.segments({account, entry: row.entry, limit: row.limit, share: row.use.share, rate: row.use.forecast === null ? null : row.use.forecast.rate}, box, now, settings.forecast).map((segment) => {
      const node = h("span", {class: "cal-seg", "data-kind": segment.kind, "data-pace": segment.paceName || "none", "data-start": String(segment.start), ...(segment.color ? {} : {"data-tone": "neutral"}),
        title: AccountCalendar.segmentText(segment, accountDate)});
      if (segment.color) {
        node.style.setProperty("--seg", segment.color);
      }
      return calendarPlace(node, box, segment.from, segment.to);
    });
    const marks = AccountCalendar.marks(account, box).map((mark) => calendarPlace(h("span", {class: "cal-mark", "data-mark": mark.kind, "data-at": String(mark.at),
      title: AccountCalendar.markText(mark.kind, mark.at, accountDate)}, AccountCalendar.SYMBOLS[mark.kind]), box, mark.at, null));
    const today = calendarPlace(h("span", {class: "cal-today", title: `Today, ${accountDate(now)}`}), box, now, null);
    return h("div", {class: isActive ? "cal-row cal-current" : "cal-row", role: "listitem", "data-cal-account": account.id, "data-state": row.state, ...(isActive ? {"data-active": ""} : {})},
      h("span", {class: "cal-name", title: `${account.provider} · ${account.email}: ${row.reason}`}, account.email), h("div", {class: "cal-track"}, segments, marks, today));
  }

  /**
   * @param rows - accountRows() in the default order.
   * @param data - /api/accounts.
   * @param now - epoch milliseconds.
   * @returns the calendar: the span switch, the month ticks and a timeline row per account that is not inactive.
   */
  function accountCalendar(rows, data, now) {
    const span = settings.accounts.span;
    const box = AccountCalendar.frame(span, now);
    const shown = AccountCalendar.visible(rows);
    return h("div", {class: "acc-cal", "data-cal": span, title: `${accountDate(box.from)} – ${accountDate(box.to)}`},
      h("div", {class: "cal-grid", role: "list", "aria-label": "Active subscriptions"},
        h("div", {class: "cal-row cal-axis", "aria-hidden": "true"}, h("span", {class: "cal-name"}), h("div", {class: "cal-track"}, calendarTicks(box))),
        shown.length ? shown.map((row) => calendarRow(row, data.active, box, now)) : h("p", {class: "muted"}, "No active account to show.")));
  }
