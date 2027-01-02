  const ACCOUNT_LABELS = {provider: "Provider", email: "Email", reset: "Weekly reset", resubscribe: "Resubscribe", autorenew: "Autorenew", limit: "Weekly token limit", note: "Note"};
  const ACCOUNT_INPUTS = {provider: ["text", {maxlength: 40}], email: ["email", {}], resubscribe: ["date", {}], limit: ["number", {min: 0, step: 1}], note: ["text", {maxlength: 200, "data-history": null, "data-no-history": "a note may hold a key"}]};
  const CELL_HINT = "click or Enter edits; Enter or leaving the cell saves, Esc restores";
  const blankAccount = () => ({id: "", provider: "", email: "", reset: {day: 1, time: "00:00"}, resubscribe: "", autorenew: false, limit: null, note: ""});
  const cellOwner = (account) => account.email || "the new account";

  /**
   * @param account - the account a cell was drawn with.
   * @returns its newest version: the draft as edited so far, or the stored account as the last save or fetch left
   * it, so a second cell edited before the redraw keeps the first cell's change.
   */
  function currentAccount(account) {
    if (account.id === "") {
      return accountsView.draft || account;
    }
    return (accountsView.data && accountsView.data.accounts.find((item) => item.id === account.id)) || account;
  }

  /**
   * @param account - a stored account or the draft.
   * @param field - an editable key of AccountState.KEYS.
   * @param now - epoch milliseconds.
   * @returns the text a cell shows for the field; the reset of a stored account as its next date and time.
   */
  function cellText(account, field, now) {
    if (field === "reset") {
      return account.id ? absolute.format(new Date(Resources.nextMoment(account.reset, now))) : momentText(account.reset);
    }
    if (field === "limit") {
      return account.limit === null ? "–" : String(account.limit);
    }
    return account[field] || "–";
  }

  /**
   * @param account - a stored account or the draft (id "").
   * @param field - an editable key of AccountState.KEYS except autorenew.
   * @param shown - what the cell shows while not edited.
   * @param hint - its tooltip, else the edit hint.
   * @returns a focusable cell that a click or Enter turns into the fitting input.
   */
  function accountCell(account, field, shown, hint) {
    const cell = h("td", {class: "acc-cell", tabindex: "0", "data-cell": field, title: hint ? `${hint}; ${CELL_HINT}` : `${ACCOUNT_LABELS[field]}: ${CELL_HINT}`, "aria-label": `${ACCOUNT_LABELS[field]} of ${cellOwner(account)}`}, shown);
    cell.addEventListener("click", () => editCell(cell, account, field));
    cell.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && event.target === cell) {
        event.preventDefault();
        editCell(cell, account, field);
      }
    });
    return cell;
  }

  function cellEditor(field, account) {
    const label = `${ACCOUNT_LABELS[field]} of ${cellOwner(account)}`;
    if (field === "reset") {
      const day = h("select", {class: "field acc-input", "aria-label": `${label}: weekday`}, ACCOUNT_DAYS.map((name, index) => h("option", {value: String(index), ...(account.reset.day === index ? {selected: true} : {})}, name)));
      const time = h("input", {type: "time", class: "field acc-input", "aria-label": `${label}: time`, value: account.reset.time});
      return {root: h("span", {class: "acc-edit acc-pair"}, day, time), read: () => ({day: day.value, time: time.value}), focus: () => day.focus()};
    }
    const [type, extra] = ACCOUNT_INPUTS[field];
    const value = field === "limit" ? (account.limit === null ? "" : String(account.limit)) : account[field];
    const input = h("input", {type, class: `field acc-input acc-input-${field}`, "aria-label": label, value, "data-history": `account-${field}`, ...extra});
    return {root: h("span", {class: "acc-edit"}, input), read: () => input.value, focus: () => input.focus()};
  }

  /**
   * @param account - a stored account or the draft (id "").
   * @param field - the changed key.
   * @param value - its new value.
   * @returns null once saved (or kept in the draft until provider and email are both set), else the error text.
   * A stored account goes to the save API with every other field as stored; the draft is added once complete.
   */
  async function saveCell(account, field, value) {
    const latest = currentAccount(account);
    if (latest.id === "") {
      const draft = AccountState.withField(latest, field, value);
      accountsView.draft = {...draft, id: ""};
      if (draft.provider === "" || draft.email === "") {
        return null;
      }
      const result = await sendJson("/api/accounts", {id: "", account: draft});
      if (!result.ok) {
        return result.text || fail(result)[0];
      }
      accountsView.draft = null;
      noteHint("note", result.data);
      return null;
    }
    const result = await sendJson("/api/accounts", {id: latest.id, account: AccountState.withField(latest, field, value)});
    if (!result.ok) {
      return result.text || fail(result)[0];
    }
    if (accountsView.data && result.data) {
      accountsView.data.accounts = accountsView.data.accounts.map((item) => (item.id === account.id ? result.data : item));
    }
    noteHint(field, result.data);
    return null;
  }

  function cellError(cell, text) {
    let note = cell.querySelector(".acc-cell-error");
    if (!note) {
      note = h("span", {class: "acc-cell-error", role: "alert", "data-cell-error": ""});
      cell.append(note);
    }
    note.textContent = text;
    cell.setAttribute("data-error", "");
  }

  /**
   * @param cell - an accountCell().
   * @param account - its account or the draft.
   * @param field - its key.
   * Swaps the cell for its input and holds the Accounts redraw until Enter or leaving it saves, or Esc restores.
   */
  function editCell(cell, account, field) {
    if (cell.hasAttribute("data-editing")) {
      return;
    }
    if (field === "note") {
      coverNote();
    }
    const shown = [...cell.childNodes];
    const editor = cellEditor(field, account);
    const key = `edit:${account.id || "new"}:${field}`;
    let done = false;
    accountsView.held.set(key, {timer: 0});
    cell.setAttribute("data-editing", "");
    cell.replaceChildren(editor.root);
    const finish = () => {
      done = true;
      accountsView.held.delete(key);
      cell.removeAttribute("data-editing");
      cell.removeAttribute("data-error");
    };
    const restore = () => {
      finish();
      cell.replaceChildren(...shown);
      cell.focus({preventScroll: true});
      drawAccounts();
    };
    const commit = async () => {
      if (done || cell.hasAttribute("data-saving")) {
        return;
      }
      const parsed = AccountState.parseCell(field, editor.read());
      if (parsed.error) {
        cellError(cell, parsed.error);
        return;
      }
      if (AccountState.same(currentAccount(account)[field], parsed.value)) {
        restore();
        return;
      }
      cell.setAttribute("data-saving", "");
      const failed = await saveCell(account, field, parsed.value);
      cell.removeAttribute("data-saving");
      if (failed !== null) {
        cellError(cell, failed);
        return;
      }
      finish();
      if (account.id === "" && accountsView.draft) {
        drawAccounts();
        return;
      }
      if (account.id !== "") {
        cell.replaceChildren(cellText(currentAccount(account), field, Date.now()));
        cell.focus({preventScroll: true});
      }
      fetchAccounts();
    };
    editor.root.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        event.stopPropagation();
        commit();
      } else if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        restore();
      }
    });
    // Trip-wire: the mic sweep (page-mic.js) moves a focused text field into its frame and focuses it again, and Chromium fires focusout for that move; only a focus still outside the editor once the task ends commits.
    editor.root.addEventListener("focusout", (event) => {
      if (editor.root.contains(event.relatedTarget)) {
        return;
      }
      window.setTimeout(() => {
        if (!editor.root.contains(document.activeElement)) {
          commit();
        }
      }, 0);
    });
    editor.focus();
  }

  /**
   * @param account - a stored account or the draft.
   * @returns the Autorenew cell: a yes or no toggle that a click or Enter flips and saves at once.
   */
  function autorenewCell(account) {
    const cell = h("td", {"data-cell": "autorenew"});
    const toggle = h("button", {type: "button", class: "btn small ghost acc-toggle", "aria-pressed": String(account.autorenew),
      ...named(`Autorenew of ${cellOwner(account)}`, "Autorenew: click or Enter flips it and saves; with it off the account ends at its resubscribe date")}, account.autorenew ? "yes" : "no");
    toggle.addEventListener("click", async () => {
      toggle.disabled = true;
      const failed = await saveCell(account, "autorenew", !currentAccount(account).autorenew);
      toggle.disabled = false;
      if (failed !== null) {
        cellError(cell, failed);
        return;
      }
      if (account.id === "" && accountsView.draft) {
        drawAccounts();
        return;
      }
      fetchAccounts();
    });
    cell.append(toggle);
    return cell;
  }

  /**
   * @param account - a stored account or the draft.
   * @returns the remove button: the first click arms it, the second removes the account; on the draft it drops the
   * unsaved row.
   */
  function removeAccountButton(account) {
    if (account.id === "") {
      return iconBtn("bi-x-lg", "Discard the new account", "btn small ghost", () => {
        accountsView.draft = null;
        drawAccounts();
      }, "Discard: drop this unsaved row");
    }
    const button = iconBtn("bi-trash", `Remove ${account.email}`, "btn small ghost acc-remove", async () => {
      if (!button.hasAttribute("data-armed")) {
        button.setAttribute("data-armed", "");
        button.setAttribute("aria-label", `Confirm removing ${account.email}`);
        button.title = "Click again to remove this account";
        return;
      }
      const result = await sendJson(`/api/accounts/${account.id}/delete`, {});
      if (!result.ok) {
        toast("Account: not removed", fail(result), false);
        return;
      }
      fetchAccounts();
    }, "Remove this account: a second click confirms");
    button.addEventListener("blur", () => {
      button.removeAttribute("data-armed");
      button.setAttribute("aria-label", `Remove ${account.email}`);
      button.title = "Remove this account: a second click confirms";
    });
    return button;
  }

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns the Active cell: only its icon, the tooltip naming the reason.
   */
  /**
   * @param row - an accountRows() row of a stored account.
   * @param pinned - whether the hub stores a pin on this account.
   * @returns the Active cell: the state symbol and the pin toggle, which signs a pin or an unpin with the passkey.
   */
  function activeCell(row, pinned) {
    const label = pinned ? `Unpin ${row.account.email}` : `Pin ${row.account.email}`;
    const hint = pinned ? "Unpin: the sign-in of Claude Code names the active account again; signed with the passkey" : "Pin as the active account until Claude Code signs in with another one; signed with the passkey";
    const toggle = iconBtn(pinned ? "bi-pin-angle-fill" : "bi-pin-angle", label, "btn small ghost acc-pin", () => pinAccount(row.account, !pinned), hint);
    toggle.setAttribute("aria-pressed", String(pinned));
    toggle.setAttribute("data-pin", row.account.id);
    return h("td", {class: "acc-state", "data-state": row.state, ...named(AccountState.LABELS[row.state], row.reason)}, AccountState.SYMBOLS[row.state], toggle);
  }

  /**
   * @param account - the stored account of the row.
   * @param on - true pins it, false removes the pin.
   * @returns nothing; the table redraws from the view the hub sends back once the passkey signed.
   */
  async function pinAccount(account, on) {
    const id = on ? account.id : "";
    const label = on ? `Pin ${account.email}` : `Unpin ${account.email}`;
    const signed = await signedProof("/api/accounts/pin/sign", {id}, label, undefined, [SignItems.items.accountPin(id)]);
    if (!signed) {
      return;
    }
    const result = await sendJson("/api/accounts/pin", {id, proof: signed.proof});
    if (!result.ok) {
      toast(`${label}: not saved`, fail(result), false);
      return;
    }
    accountsView.data = result.data;
    drawAccounts();
  }

  function draftRow(draft) {
    const none = () => h("td", {class: "muted"}, "–");
    return h("tr", {"data-account": "new", "data-draft": "", title: "Not stored yet: the row is added once provider and email are set"},
      h("td", {class: "acc-state", ...named("Not stored yet", "Not stored yet: set provider and email to add it")}, "+"),
      accountCell(draft, "provider", cellText(draft, "provider", 0)), accountCell(draft, "email", cellText(draft, "email", 0)), accountCell(draft, "reset", cellText(draft, "reset", 0)),
      accountCell(draft, "resubscribe", cellText(draft, "resubscribe", 0)), autorenewCell(draft), accountCell(draft, "limit", cellText(draft, "limit", 0)),
      none(), none(), none(), none(), accountCell(draft, "note", cellText(draft, "note", 0)), h("td", {}, removeAccountButton(draft)));
  }

  function addAccountRow() {
    if (!accountsView.draft) {
      accountsView.draft = blankAccount();
    }
    drawAccounts();
    const cell = accountsView.body && accountsView.body.querySelector('tr[data-draft] [data-cell="provider"]');
    if (cell) {
      editCell(cell, accountsView.draft, "provider");
    }
  }
