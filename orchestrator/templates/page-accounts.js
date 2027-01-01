  const ACCOUNT_DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const ACCOUNT_COLUMNS = [
    ["active", "Active"], ["provider", "Provider"], ["email", "Email"], ["next", "Next reset"], ["resubscribe", "Resubscribe"], ["autorenew", "Autorenew"], ["limit", "Limit"],
    ["since", "Since reset"], ["today", "Today"], ["total", "Total"], ["usage", null], ["note", "Note"], ["", ""],
  ];
  const ACCOUNT_SORTS = {
    active: (row) => AccountState.RANK[row.state], provider: (row) => row.account.provider, email: (row) => row.account.email, next: (row) => row.next,
    resubscribe: (row) => row.account.resubscribe || null, autorenew: (row) => Number(row.account.autorenew), limit: (row) => row.limit, since: (row) => row.used.since,
    today: (row) => row.used.today, total: (row) => row.used.total, usage: (row) => row.use.share, note: (row) => row.account.note || null,
  };
  const ACCOUNT_PAGE = "resources-accounts";
  const accountsView = {data: null, busy: false, again: false, body: null, toggle: null, show: null, chip: null, chipToggle: null, viewSwitch: null, held: new Map(), at: -Infinity, draft: null, sort: null};
  const momentText = (moment) => `${ACCOUNT_DAYS[moment.day]} ${moment.time}`;

  function accountsPanel() {
    const body = h("div", {class: "acc-body"});
    accountsView.body = body;
    const add = iconBtn("bi-plus-lg", "Add account", "btn small soft", addAccountRow, "Add account: an empty row in the table to fill in place; kept on this host only");
    const panel = h("section", {class: "card res-panel res-accounts", "data-panel": "resources-accounts", "aria-label": "Accounts"},
      h("div", {class: "res-head", "data-legend-slot": ""}, h("span", {class: "res-title", title: "Accounts", "aria-label": "Accounts"}, icon("bi-person-badge")), h("span", {class: "acc-title"}, "Accounts"), h("span", {class: "spacer"}),
        accountViewSwitch(), usageShowSwitch(), forecastToggle(), accountsExportMenu(), accountsImportButton(), add), body);
    return {panel, body};
  }

  function accountsExportMenu() {
    const link = (format, label) => h("a", {class: "menu-item", href: `/api/accounts/export?format=${format}`, download: "", "data-export": format, ...named(label, `${label}: download every stored account; the hub keeps no copy`)}, label);
    return h("details", {class: "menu acc-export"}, h("summary", {class: "btn small soft icon-only", ...named("Export accounts", "Export: download the accounts as CSV or TSV")}, icon("bi-download")),
      h("div", {class: "menu-box end", role: "group", "aria-label": "Export format"}, link("csv", "CSV"), link("tsv", "TSV")));
  }

  function accountsImportButton() {
    const picker = h("input", {type: "file", accept: ".csv,.tsv,.txt,text/csv,text/tab-separated-values", hidden: true, "aria-label": "Import file", "data-import-file": ""});
    picker.addEventListener("change", async () => {
      const file = picker.files[0];
      picker.value = "";
      if (file) {
        accountImportSheet(file.name, bytesBase64(await file.arrayBuffer()));
      }
    });
    return h("span", {class: "acc-import"}, picker, iconBtn("bi-upload", "Import accounts", "btn small soft", () => picker.click(), "Import: a CSV or TSV file, mapped to the fields and previewed before anything is saved"));
  }

  function bytesBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let start = 0; start < bytes.length; start += 0x8000) {
      binary += String.fromCharCode(...bytes.subarray(start, start + 0x8000));
    }
    return btoa(binary);
  }

  async function fetchAccounts() {
    if (accountsView.busy) {
      accountsView.again = true;
      return;
    }
    accountsView.busy = true;
    accountsView.at = nowSeconds();
    try {
      const response = await fetch("/api/accounts", {cache: "no-store"});
      if (response.ok) {
        accountsView.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    accountsView.busy = false;
    drawAccounts();
    if (accountsView.again) {
      accountsView.again = false;
      await fetchAccounts();
    }
  }

  /**
   * @param data - /api/accounts: {accounts, active, usage, estimates, use, reader}.
   * @param now - epoch milliseconds.
   * @returns the table rows: each account with the weekly reset last read, else the one written by hand, its next
   * reset, usage entry, usage, limit (its own, else the estimate of its value by hand, else null), whether that limit
   * is estimated, the elapsed week share in percent, its AccountUse.current() use, the bar {share, used} of it, share 0
   * and used null while nobody knows it, and its computed AccountState.state() with the reason, in
   * AccountState.order(), then one unassigned row for the tokens of no stored account, when there are any.
   */
  function accountRows(data, now) {
    const empty = {total: 0, hours: []};
    const estimates = data.estimates || {};
    const rows = data.accounts.map((stored) => {
      const told = data.use[stored.id];
      const account = told.resets === null ? stored : {...stored, reset: AccountUse.momentOf(told.resets)};
      const entry = data.usage[account.email] || empty;
      const estimated = account.limit === null && Number.isFinite(estimates[account.id]);
      const limit = account.limit !== null ? account.limit : estimated ? estimates[account.id] : null;
      const last = Resources.lastMoment(account.reset, now);
      const next = Resources.nextMoment(account.reset, now);
      const use = AccountUse.current(told, last);
      const share = use.share === null ? 0 : use.share;
      const bar = {share, used: use.share === null || limit === null ? null : Math.round((share * limit) / 100)};
      const state = AccountState.state(account, use.share, now);
      return {account, entry, limit, estimated, week: UsageBar.weekShare(last, next, now), use, bar, next, used: Resources.accountUsage(entry, account.reset, now),
        state, reason: AccountState.reason(account, state, use.share, absolute.format(new Date(next)))};
    });
    const known = new Set(data.accounts.map((account) => account.email));
    const rest = Object.entries(data.usage).filter(([email]) => !known.has(email)).map(([, entry]) => entry);
    const unassigned = {total: rest.reduce((sum, entry) => sum + entry.total, 0), hours: rest.flatMap((entry) => entry.hours)};
    const ordered = AccountState.order(rows, data.active);
    return unassigned.total ? [...ordered, {account: null, next: null, used: Resources.accountUsage(unassigned, null, now)}] : ordered;
  }

  /**
   * @param row - an accountRows() row.
   * @param data - /api/accounts: active the resolved active email, pinned the pinned account id or null.
   * @param now - epoch milliseconds.
   * @returns the table row: the active one marked acc-active, the tint of AccountState.tint() in data-tint.
   */
  function accountRow(row, data, now) {
    const count = (value) => (value === null ? "–" : Resources.compact(value));
    if (row.account === null) {
      return h("tr", {class: "acc-unassigned", "data-account": ""}, h("td", {colspan: 7}, "Unassigned: sessions the SessionStart hook mapped to no stored account"),
        h("td", {}, "–"), h("td", {}, count(row.used.today)), h("td", {}, count(row.used.total)), h("td", {}, "–"), h("td", {}), h("td", {}));
    }
    const {account} = row;
    const isActive = account.email === data.active;
    const isPinned = account.id === data.pinned;
    const classes = [isActive ? "acc-active" : "", row.state === "inactive" ? "acc-inactive" : ""].filter(Boolean).join(" ");
    const why = isPinned ? "Pinned as the active account until Claude Code signs in with another one" : "The account Claude Code is signed in with on this computer";
    const pill = isActive ? h("span", {class: "pill", "data-tone": "ok", title: why}, isPinned ? "pinned" : "active") : null;
    const limit = row.estimated ? `≈ ${Resources.compact(row.limit)}` : cellText(account, "limit", now);
    const tone = AccountState.tint(row.use.share, row.state);
    return h("tr", {"data-account": account.id, "data-state": row.state, ...(isActive ? {"data-active": ""} : {}), ...(isPinned ? {"data-pinned": ""} : {}), ...(tone ? {"data-tint": tone} : {}), ...(classes ? {class: classes} : {})},
      activeCell(row, isPinned), accountCell(account, "provider", cellText(account, "provider", now)), accountCell(account, "email", [account.email, pill]),
      accountCell(account, "reset", cellText(account, "reset", now), `Weekly reset ${momentText(account.reset)}${row.use.resets === null ? "" : ", as last read; it wins over one written by hand"}`), accountCell(account, "resubscribe", cellText(account, "resubscribe", now)),
      autorenewCell(account), accountCell(account, "limit", limit, row.estimated ? `Weekly token limit: none stored, ${row.limit} estimated from the value by hand` : ""),
      h("td", {}, count(row.used.since)), h("td", {}, count(row.used.today)), h("td", {}, count(row.used.total)),
      useCell(row),
      accountCell(account, "note", cellText(account, "note", now)), h("td", {}, removeAccountButton(account)));
  }

  /**
   * @param rows - accountRows() in the default order.
   * @returns the stored rows sorted by the column head picked (accountsView.sort), the default order without one,
   * and the unassigned row last either way.
   */
  function sortedAccountRows(rows) {
    const stored = rows.filter((row) => row.account !== null);
    const rest = rows.filter((row) => row.account === null);
    const sort = accountsView.sort;
    return [...(sort ? AccountState.sortRows(stored, ACCOUNT_SORTS[sort.key], sort.dir) : stored), ...rest];
  }

  function accountHeads() {
    const sort = accountsView.sort;
    return ACCOUNT_COLUMNS.map(([key, name]) => {
      const label = name === null ? (usageShowsUsed() ? "Used" : "Remaining") : name;
      const dir = sort && sort.key === key ? sort.dir : null;
      const extra = {...(key === "usage" ? {"data-usage-head": ""} : {}), ...(dir ? {"aria-sort": dir === "asc" ? "ascending" : "descending"} : {})};
      if (key === "") {
        return h("th", {scope: "col"}, "");
      }
      const flip = h("button", {type: "button", class: "acc-sort", "data-sort": key, title: `Sort by ${label}: a click ascending, a second descending, a third the default order`, on: {click: () => {
        accountsView.sort = AccountState.nextSort(accountsView.sort, key);
        drawAccounts();
      }}}, label, dir ? h("span", {class: "acc-sort-dir", "aria-hidden": "true"}, dir === "asc" ? " ▲" : " ▼") : null);
      return h("th", {scope: "col", ...extra}, flip);
    });
  }

  const usageShowsUsed = () => settings.accounts.show === "used";

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns the Used or Remaining cell text as the switch picks it: the percent, a dash while nobody knows the use.
   */
  function usageValue(row) {
    if (row.use.share === null) {
      return "–";
    }
    return `${Math.round(usageShowsUsed() ? row.bar.share : Math.max(0, 100 - row.bar.share))} %`;
  }

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns the tokens used or left as the switch picks it, for the tooltip; "" without a limit or its estimate.
   */
  function usageTokens(row) {
    if (row.use.share === null || row.bar.used === null) {
      return "";
    }
    return usageShowsUsed() ? `; ${Resources.compact(row.bar.used)} tokens used` : `; ${Resources.compact(Math.max(0, row.limit - row.bar.used))} tokens left`;
  }

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns what the value rests on, for its tooltip.
   */
  function usageBasis(row) {
    const basis = {
      read: "Read from Claude Code on this computer", hand: "Set by hand", estimated: `Estimated: the tokens since the last reset of the limit ${row.limit}`,
      reset: "Another computer may use the account since its reset, so its use is not known", none: "Nobody read the use of this account yet",
    };
    return `${basis[row.use.kind]}${usageTokens(row)}${row.use.share === null ? "" : `; ${UsageBar.paceText(row.bar.share, row.week)}`}`;
  }

  function accountsContent(data) {
    if (data === null) {
      return h("p", {class: "muted"}, "…");
    }
    const now = Date.now();
    const rows = accountRows(data, now);
    const draft = accountsView.draft;
    if (!rows.length && !draft) {
      return h("p", {class: "muted"}, "No account yet. Add one: it stays on this host, in the hub's state only.");
    }
    if (settings.accounts.view === "calendar") {
      return h("div", {class: "acc-content"}, accountAdvice(rows, data), accountCalendar(rows, data, now));
    }
    return h("div", {class: "acc-content"}, accountAdvice(rows, data), h("div", {class: "acc-scroll"}, h("table", {class: "acc-table"},
      h("thead", {}, h("tr", {}, accountHeads())),
      h("tbody", {}, draft ? draftRow(draft) : null, sortedAccountRows(rows).map((row) => accountRow(row, data, now))))));
  }

  /**
   * @param node - the focused element inside the Accounts body, or null.
   * @returns a selector that finds its twin after a redraw: the cell of its field in its account's row; null for
   * anything else.
   */
  function accountFocusKey(node) {
    if (!node) {
      return null;
    }
    const row = node.closest("tr[data-account]");
    const cell = node.closest("[data-cell]");
    return row && cell ? `tr[data-account="${row.getAttribute("data-account")}"] [data-cell="${cell.getAttribute("data-cell")}"]${node.tagName === "BUTTON" ? " button" : ""}` : null;
  }

  function drawAccounts() {
    const body = accountsView.body;
    drawAccountHead();
    drawAccountChip();
    if (!body || !body.isConnected || accountsView.held.size) {
      return;
    }
    const active = document.activeElement;
    const focused = active && body.contains(active) ? accountFocusKey(active) : null;
    body.replaceChildren(accountColumnsShown(accountsContent(accountsView.data)));
    const again = focused ? body.querySelector(focused) : null;
    if (again) {
      again.focus({preventScroll: true});
    }
  }

  function homeAccounts() {
    homeFetch("accounts", fetchAccounts);
    return h("div", {class: "acc-body"}, accountColumnsShown(accountsContent(accountsView.data)));
  }

  /**
   * @returns the Columns section of the Accounts funnel: one item per named column of ACCOUNT_COLUMNS.
   */
  const accountColumnItems = () => ACCOUNT_COLUMNS.filter(([key]) => key !== "").map(([key, name]) => ({id: key, label: name === null ? (usageShowsUsed() ? "Used" : "Remaining") : name}));

  /**
   * @param root - an Accounts body part as accountsContent() drew it, on the page or its Home tile.
   * @returns root, the columns of its table hidden as the Columns section of ACCOUNT_PAGE keeps them for both (250).
   */
  function accountColumnsShown(root) {
    const table = root.querySelector("table.acc-table");
    if (table) {
      Funnel.hideColumns(table, ACCOUNT_COLUMNS.map(([key]) => key), Funnel.flipped(ACCOUNT_PAGE, "columns"));
    }
    return root;
  }
  Funnel.section(ACCOUNT_PAGE, {kind: "columns", name: "Accounts", items: accountColumnItems, onChange: () => {
    drawAccounts();
    drawHome();
  }});

  const IMPORT_FIELDS = [
    ["provider", "Provider"], ["email", "Email"], ["reset", "Next reset (day and time)"], ["reset_day", "Reset day"], ["reset_time", "Reset time"], ["resubscribe", "Resubscribe"], ["autorenew", "Autorenew"],
    ["limit", "Weekly token limit"], ["note", "Note"],
  ];
  const IMPORT_SEPARATORS = [["", "Detect"], [",", "Comma"], [";", "Semicolon"], ["\t", "Tab"]];

  function accountImportSheet(name, file) {
    const state = {file, separator: "", mapping: null, choices: {}, result: null};
    const box = h("div", {class: "acc-import-body"}, h("p", {class: "muted"}, "…"));
    const run = async () => {
      const result = await sendJson("/api/accounts/import/preview", {file: state.file, separator: state.separator, mapping: state.mapping, choices: state.choices});
      if (!result.ok) {
        box.replaceChildren(h("p", {class: "muted", "data-import-refused": ""}, fail(result)[0]));
        return;
      }
      state.result = result.data;
      box.replaceChildren(...importContent(state, run));
    };
    openSheet(`Import accounts: ${name}`, [h("p", {class: "muted"}, "Nothing is saved before Apply; accounts not in the file stay."), box], true);
    run();
  }

  function importMapping(state, run) {
    const {columns, mapping} = state.result;
    const select = (field, label) => h("label", {class: "acc-field"}, h("span", {}, label), h("select", {class: "field", "aria-label": `${label} column`, "data-map": field, on: {change: (event) => {
      state.mapping = {...state.result.mapping, [field]: event.target.value === "" ? null : Number(event.target.value)};
      run();
    }}}, h("option", {value: ""}, "not in file"), columns.map((column, index) => h("option", {value: String(index), ...(mapping[field] === index ? {selected: true} : {})}, column || `column ${index + 1}`))));
    const separator = h("label", {class: "acc-field"}, h("span", {}, "Separator"), h("select", {class: "field", "aria-label": "Separator", "data-separator": "", on: {change: (event) => {
      state.separator = event.target.value;
      state.mapping = null;
      run();
    }}}, IMPORT_SEPARATORS.map(([value, label]) => h("option", {value, ...(state.separator === value ? {selected: true} : {})}, label))));
    return h("div", {class: "acc-form"}, separator, IMPORT_FIELDS.map(([field, label]) => select(field, label)));
  }

  function importChoice(state, row, run) {
    if (row.status !== "update") {
      return null;
    }
    const email = row.account.email;
    return h("select", {class: "field", "aria-label": `Conflict ${email}`, "data-choice": email, on: {change: (event) => {
      state.choices = {...state.choices, [email]: event.target.value};
      run();
    }}}, ["overwrite", "keep"].map((choice) => h("option", {value: choice, ...(row.choice === choice ? {selected: true} : {})}, choice)));
  }

  function importRow(state, row, run) {
    const detail = row.status === "error" ? row.error : row.status === "update" ? row.changed.join(", ") : "";
    const who = row.account ? `${row.account.provider} · ${row.account.email}` : "–";
    return h("tr", {"data-import-row": row.status}, h("td", {}, String(row.line)), h("td", {}, h("span", {class: "pill", "data-tone": row.status === "error" ? "bad" : "ok"}, row.status)),
      h("td", {}, who), h("td", {}, detail), h("td", {}, importChoice(state, row, run)));
  }

  function importAll(state, run) {
    const updates = state.result.rows.filter((row) => row.status === "update");
    if (!updates.length) {
      return null;
    }
    const all = (choice) => btn(`All ${choice}`, "btn small ghost", () => {
      state.choices = Object.fromEntries(updates.map((row) => [row.account.email, choice]));
      run();
    });
    return h("div", {class: "actions", role: "group", "aria-label": "Every conflict"}, all("overwrite"), all("keep"));
  }

  function importContent(state, run) {
    const {rows, missing, errors} = state.result;
    const blocked = missing.length > 0 || errors > 0 || rows.length === 0;
    const apply = h("button", {type: "button", class: "btn primary", "data-import-apply": "", ...(blocked ? {disabled: true} : {})}, icon("bi-check-lg"), "Apply");
    apply.addEventListener("click", () => applyImport(state, run));
    const notice = missing.length ? h("p", {class: "muted", "data-import-missing": ""}, `Missing: ${missing.join(", ")}`) : null;
    const table = rows.length ? h("div", {class: "acc-scroll"}, h("table", {class: "acc-table"},
      h("thead", {}, h("tr", {}, ["Line", "Status", "Account", "Changes or error", "Conflict"].map((label) => h("th", {scope: "col"}, label)))),
      h("tbody", {}, rows.map((row) => importRow(state, row, run))))) : null;
    return [importMapping(state, run), notice, importAll(state, run), table, h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), apply)].filter(Boolean);
  }

  async function applyImport(state, run) {
    const result = await sendJson("/api/accounts/import/apply", {file: state.file, separator: state.separator, mapping: state.result.mapping, choices: state.choices, digest: state.result.digest});
    if (result.status === 409) {
      toast("Import: the accounts changed meanwhile", ["The preview was refreshed; check it and apply again."], false);
      run();
      return;
    }
    if (!result.ok) {
      toast("Import: not applied", fail(result), false);
      return;
    }
    closeSheet();
    fetchAccounts();
    toast("Import applied", [`${result.data.added} added, ${result.data.updated} updated, ${result.data.kept} kept, ${result.data.unchanged} unchanged`], true);
  }
