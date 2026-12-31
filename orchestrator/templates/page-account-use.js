  const HAND_HINT = "a double click or Enter sets it by hand";

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns the line below the bar: what kind of value it is, how old, and when the week is used up.
   */
  function useLine(row) {
    const {use} = row;
    const age = use.at === null ? null : [use.kind === "reset" ? ", last read " : " ", when(use.at)];
    return h("div", {class: "acc-use", "data-use-kind": use.kind}, h("span", {class: "acc-kind"}, AccountUse.KINDS[use.kind], age),
      h("span", {class: "acc-ahead", "data-ahead": ""}, AccountUse.forecastText(use, dayTime)));
  }

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns one line per meter that counts for a single model only, with its age when the account shows a newer value; it
   * never moves the bar of the account.
   */
  const modelLines = (row) => row.use.models.map((model) => h("div", {class: "acc-model", "data-model": model.name, "data-tip": `Counts for ${model.name} alone; resets on ${dayTime(model.resets * 1000)}`},
    h("span", {}, model.name), h("span", {}, `${Math.round(model.share)} %`, model.at === row.use.at ? null : [", read ", when(model.at)])));

  /**
   * @param row - an accountRows() row of a stored account.
   * @returns the cell with value, bar, kind, age, forecast and the meters of single models; a double click or Enter
   * opens the value, and only the answered question stores it.
   */
  function useCell(row) {
    const {account} = row;
    const cell = h("td", {class: "acc-use-cell", tabindex: "0", "data-cell": "usage", "data-tip": `${usageBasis(row)}; ${HAND_HINT}`, "aria-label": `Use of ${account.email}: ${usageValue(row)}, ${AccountUse.KINDS[row.use.kind]}; ${HAND_HINT}`},
      h("div", {class: "acc-left"}, h("span", {"data-usage-value": ""}, usageValue(row)), usageBar(row)), useLine(row), modelLines(row));
    cell.addEventListener("dblclick", () => openUse(cell, row));
    cell.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && event.target === cell) {
        event.preventDefault();
        openUse(cell, row);
      }
    });
    return cell;
  }

  /**
   * @param cell - useCell().
   * @param row - its row.
   * Swaps the cell for a percent field and holds the Accounts redraw; Enter asks askUse(), Esc or leaving it restores.
   */
  function openUse(cell, row) {
    if (cell.hasAttribute("data-editing")) {
      return;
    }
    const {account} = row;
    const shown = [...cell.childNodes];
    const key = `use:${account.id}`;
    const field = h("input", {type: "number", class: "field acc-input acc-input-use", min: 0, max: 100, step: "any", "aria-label": `Used percent of ${account.email}`, value: row.use.share === null ? "" : String(row.use.share)});
    accountsView.held.set(key, {timer: 0});
    cell.setAttribute("data-editing", "");
    cell.replaceChildren(h("span", {class: "acc-edit"}, field, h("span", {}, "% used")));
    const restore = (focus) => {
      if (!accountsView.held.delete(key)) {
        return;
      }
      cell.removeAttribute("data-editing");
      cell.removeAttribute("data-error");
      cell.replaceChildren(...shown);
      if (focus) {
        cell.focus({preventScroll: true});
      }
      drawAccounts();
    };
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== "Escape") {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      const share = field.value === "" ? Number.NaN : Number(field.value);
      if (event.key === "Enter" && !(share >= 0 && share <= 100)) {
        cellError(cell, "a percent from 0 to 100");
        return;
      }
      restore(true);
      if (event.key === "Enter") {
        askUse(account, share);
      }
    });
    field.addEventListener("focusout", () => window.setTimeout(() => {
      if (!cell.contains(document.activeElement)) {
        restore(false);
      }
    }, 0));
    field.focus();
  }

  /**
   * @param account - the stored account.
   * @param share - the percent typed.
   * Asks before anything is stored; closing the question or Cancel stores nothing.
   */
  function askUse(account, share) {
    const store = h("button", {type: "button", class: "btn primary", "data-use-store": ""}, icon("bi-check-lg"), `Store ${share} %`);
    store.addEventListener("click", async () => {
      store.disabled = true;
      const result = await sendJson(`/api/accounts/${account.id}/calibrate`, {share});
      if (!result.ok) {
        store.disabled = false;
        toast("Use: not stored", fail(result), false);
        return;
      }
      closeSheet();
      fetchAccounts();
    });
    openSheet("Set the use by hand", [
      h("p", {"data-use-question": ""}, `Store ${share} % as the used share of ${account.email}? It shows as “by hand” until the host reads the account again.`),
      h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Cancel", "btn ghost", closeSheet), store)]);
    store.focus({preventScroll: true});
  }

  /**
   * @param rows - accountRows().
   * @param data - /api/accounts, its reader the last run on the host.
   * @returns what to do above the table: the account to take now with the reason, the one filled up next, and how
   * the last look of the host went; null without a stored account.
   */
  function accountAdvice(rows, data) {
    const stored = rows.filter((row) => row.account !== null);
    const advice = AccountUse.take(stored);
    const next = AccountUse.refill(stored);
    const trouble = AccountUse.troubleText(data.reader);
    const line = (key, glyph, label, words) => h("li", {[`data-advice-${key}`]: ""}, icon(glyph), h("span", {class: "acc-advice-label"}, label), h("span", {}, words));
    const lines = [
      advice && line("take", "bi-signpost", "Take now", !advice.row || advice.why === "none" ? AccountUse.takeText(advice, dayTime) : [h("strong", {}, advice.row.account.email), `: ${AccountUse.takeText(advice, dayTime)}`]),
      next && line("next", "bi-arrow-repeat", "Filled up next", [h("strong", {}, next.account.email), `, on ${dayTime(next.next)}`]),
      line("reader", trouble ? "bi-exclamation-triangle" : "bi-clock-history", "Last look", data.reader.checked === null ? trouble : [when(data.reader.checked), trouble ? `. ${trouble}` : ""]),
    ].filter(Boolean);
    return stored.length ? h("ul", {class: "acc-advice", "aria-label": "Which account to take"}, lines) : null;
  }
