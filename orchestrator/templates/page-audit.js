  const audit = {rows: [], broken: null, kinds: [], actors: [], next: null, kind: "", actor: "", q: "", dom: null, timer: null};

  function auditParams(before) {
    const params = new URLSearchParams();
    for (const [key, value] of [["kind", audit.kind], ["actor", audit.actor], ["q", audit.q], ["before", before === null ? "" : String(before)]]) {
      if (value) {
        params.set(key, value);
      }
    }
    return params.toString();
  }

  async function fetchAudit(more) {
    const found = await getJson(`/api/audit?${auditParams(more ? audit.next : null)}`);
    if (!found.ok || !found.data) {
      audit.dom.warn.hidden = false;
      audit.dom.warn.textContent = found.text.slice(0, 200) || "The audit log did not load.";
      return;
    }
    audit.rows = more ? [...audit.rows, ...found.data.rows] : found.data.rows;
    Object.assign(audit, {broken: found.data.broken, kinds: found.data.kinds, actors: found.data.actors, next: found.data.next});
    drawAudit();
  }

  function auditChoices(select, values, picked, every) {
    select.replaceChildren(h("option", {value: ""}, every), ...values.map((value) => h("option", {value, selected: value === picked}, value)));
  }

  function auditRow(row) {
    const broken = audit.broken === row.seq;
    let payload = row.payload;
    try {
      payload = JSON.stringify(JSON.parse(row.payload), null, 2);
    } catch {
      payload = row.payload;
    }
    return h("li", {class: `audit-row${broken ? " broken" : ""}`, "data-seq": String(row.seq), "data-kind": row.kind},
      h("details", {}, h("summary", {"data-tip": `Row ${row.seq}: open its payload`}, icon("bi-journal-text"), h("span", {class: "audit-when"}, new Date(row.ts * 1000).toLocaleString()), pill(row.kind, broken ? "bad" : "neutral"),
        h("span", {class: "audit-actor"}, revealed(row.actor)), h("code", {class: "audit-item"}, revealed(row.item)),
        broken ? h("span", {class: "audit-broken-mark", role: "img", ...named("Chain broken here", `Row ${row.seq} does not match the chain: it or the row before it was altered`)}, icon("bi-exclamation-octagon")) : null),
      h("pre", {class: "audit-payload", "aria-label": `Payload of row ${row.seq}`}, revealedLines(payload))));
  }

  function drawAudit() {
    if (!audit.dom) {
      return;
    }
    auditChoices(audit.dom.kind, audit.kinds, audit.kind, "Every kind");
    auditChoices(audit.dom.actor, audit.actors, audit.actor, "Every actor");
    audit.dom.warn.hidden = audit.broken === null;
    audit.dom.warn.textContent = audit.broken === null ? "" : `The hash chain breaks at row ${audit.broken}: that row or the one before it was altered.`;
    audit.dom.list.replaceChildren(...(audit.rows.length ? audit.rows.map(auditRow) : [h("li", {class: "muted"}, "No audit rows match.")]));
    audit.dom.more.hidden = audit.next === null;
  }

  /**
   * @returns {HTMLElement} Stream → Audit: the Stream sub-tabs, the hub's append-only audit rows newest first, filters by kind and actor, a search, a
   * warning on a broken hash chain and More for older rows; a row opens its payload.
   */
  function auditScreen() {
    const refetch = () => {
      audit.next = null;
      fetchAudit(false);
    };
    const kind = h("select", {class: "field", "aria-label": "Kind", on: {change: () => {
      audit.kind = kind.value;
      refetch();
    }}});
    const actor = h("select", {class: "field", "aria-label": "Actor", on: {change: () => {
      audit.actor = actor.value;
      refetch();
    }}});
    const search = h("input", {class: "field", type: "search", placeholder: "Search item or payload", "data-no-history": "a narrowing search of one filter list", "aria-label": "Search the audit log", value: audit.q || null, on: {input: () => {
      window.clearTimeout(audit.timer);
      audit.timer = window.setTimeout(() => {
        audit.q = search.value.trim();
        refetch();
      }, 250);
    }}});
    audit.dom = {kind, actor, warn: h("p", {class: "audit-warn", role: "alert", hidden: true}), list: h("ol", {class: "audit-list", "aria-label": "Audit rows"}),
      more: h("button", {type: "button", class: "btn small icon-only audit-more", hidden: true, "aria-label": "Older rows", "data-tip": "Older rows: load the next page", on: {click: () => fetchAudit(true)}}, icon("bi-clock-history"))};
    window.setTimeout(refetch, 0);
    return h("section", {class: "card stack audit-tab", "data-panel": "stream/audit", "aria-label": "Audit"},
      PageBar.tools("audit", boxHead("Audit", "filters stream-head", h("div", {class: "toolbar audit-filters", role: "toolbar", "aria-label": "Audit filters"}, kind, actor, search))),
      audit.dom.warn, audit.dom.list, audit.dom.more);
  }
