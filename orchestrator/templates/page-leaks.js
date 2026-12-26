  const LEAK_CLOSE = "/api/leaks/close";
  const LEAK_CLOSE_SIGN = "/api/leaks/close/sign";
  const LEAK_ID = /^[0-9a-f]{16}$/;
  const LEAK_PROOF_SCREEN = {job: ["inbox", "its console in Tasks › Waits on Operator"], decision: ["audit", "the answered card in Stream › Audit"]};
  const leakView = {dom: null, sig: ""};

  /**
   * @param {Object} row a Leaks.rows() row.
   * @returns {HTMLElement} its Proof cell: the link to the job or card that closed it, else for an open row the Close
   * button that opens closeLeakSheet().
   */
  function leakProof(row) {
    const found = Leaks.proof(row);
    if (found) {
      const [screen, where] = LEAK_PROOF_SCREEN[found.kind];
      return h("a", {class: "leak-proof", href: Nav.hashOf(screen, null), "data-proof": found.kind, "data-ref": found.id, title: `${found.label}: ${where}`}, found.label);
    }
    return row.status === "open" ? h("button", {type: "button", class: "btn small", "data-leak-close": row.id, on: {click: () => closeLeakSheet(row)}}, icon("bi-check2-circle"), "Close") : h("span", {class: "muted"}, "–");
  }

  function leakRow(row) {
    return h("tr", {class: "leak-row", "data-leak": row.id, "data-status": row.status},
      Leaks.cells(row).map((text, at) => h("td", {class: at === 5 ? `leak-state leak-${row.status}` : "leak-cell", title: text || null}, text || "–")), h("td", {}, leakProof(row)));
  }

  function drawLeaks() {
    if (!leakView.dom || !leakView.dom.body.isConnected) {
      return;
    }
    const listed = Leaks.rows(state);
    const sig = JSON.stringify(listed);
    if (sig === leakView.sig) {
      return;
    }
    leakView.sig = sig;
    const count = Leaks.open(state);
    leakView.dom.count.textContent = `${count} open of ${listed.length}`;
    leakView.dom.body.replaceChildren(...(listed.length ? Leaks.ordered(listed).map(leakRow) : [h("tr", {}, h("td", {class: "muted", colspan: Leaks.COLUMNS.length}, "No leak reported."))]));
  }

  /**
   * @param {Object} row an open Leaks.rows() row.
   * Asks for the job or decision card that closes it and sends that close, signed with the passkey for exactly this
   * row and id (276); the hub still closes it only by a passed rotation job or a Not needed card.
   */
  function closeLeakSheet(row) {
    const id = h("input", {class: "field", type: "text", placeholder: "16-hex id", "aria-label": "Job or card id", "data-no-history": "a one-time id", spellcheck: "false"});
    const kinds = h("div", {class: "segmented", role: "radiogroup", "aria-label": "Closed by"},
      [["job", "Rotation job"], ["decision", "Not needed card"]].map(([kind, label], at) => h("label", {}, h("input", {type: "radio", name: "leak-closer", value: kind, checked: at === 0 ? true : null}), ` ${label}`)));
    const send = h("button", {type: "button", class: "btn accept", on: {click: () => {
      const ref = id.value.trim();
      const kind = kinds.querySelector("input:checked").value;
      if (!LEAK_ID.test(ref)) {
        toast("Not closed", ["Give the 16-hex id of the rotation job or the decision card."], false);
        return;
      }
      closeLeak(row, kind, ref);
    }}}, icon("bi-key"), "Close with the passkey");
    openSheet(`Close: ${row.name}`, h("div", {class: "stack leak-close-sheet", "data-leak": row.id},
      h("p", {class: "muted"}, "A rotation job closes it once it ran the row's rotation script, ended with exit 0 and passed its verify check; a decision card once you answered it Not needed with the passkey and its question names the row id."),
      kinds, id, h("div", {class: "actions"}, send)));
  }

  async function closeLeak(row, kind, ref) {
    const fields = {id: row.id, [kind]: ref};
    const signed = await signedProof(LEAK_CLOSE_SIGN, fields, `Close leak ${row.name}`, undefined, [SignItems.items.leakClose(row.id, kind, ref)]);
    if (!signed) {
      return;
    }
    const result = await sendJson(LEAK_CLOSE, {...fields, proof: signed.proof});
    toast(result.ok ? "Leak closed" : "Not closed", result.ok ? [`${row.name}: ${Leaks.STATUS[result.data.status]}`] : fail(result), result.ok);
    if (result.ok) {
      closeSheet();
    }
  }

  function drawLeakAlert() {
    const found = navButtons.get(Leaks.TAB);
    if (!found) {
      return;
    }
    const {pulse, badge} = Leaks.alert(state);
    found.button.classList.toggle("leak-alert", pulse);
    found.badge.textContent = badge;
    found.badge.hidden = !badge;
    found.badge.className = `badge${badge ? " leak-badge" : ""}`;
    found.button.setAttribute("aria-label", badge ? `Leaked credentials: ${badge} open` : "Leaked credentials");
  }

  /**
   * @returns {HTMLElement} the Leaked credentials tab (276): one row per reported leak, open ones first, with name,
   * class, owner, where, when, the rotated state and the link to the job or card that closed it.
   */
  function leaksScreen() {
    leakView.dom = {body: h("tbody", {}), count: h("span", {class: "muted leak-count", "aria-live": "polite"})};
    leakView.sig = "";
    const screen = h("section", {class: "leaks-screen", "aria-label": "Leaked credentials"},
      PageBar.tools("leaks", boxHead("Leaked credentials", "filters", leakView.dom.count)),
      h("div", {class: "leaks-scroll"}, h("table", {class: "table leaks-table"}, h("thead", {}, h("tr", {}, Leaks.COLUMNS.map((column) => h("th", {scope: "col"}, column)))), leakView.dom.body)));
    window.setTimeout(drawLeaks, 0);
    return screen;
  }
