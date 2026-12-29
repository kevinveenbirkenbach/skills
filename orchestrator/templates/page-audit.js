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
    if (!more) {
      rowRewind(audit.dom.box);
    }
    drawAudit();
  }

  function auditChoices(select, values, picked, every) {
    select.replaceChildren(h("option", {value: ""}, every), ...values.map((value) => h("option", {value, selected: value === picked}, value)));
  }

  /**
   * @param {Object} row a row of the audit log.
   * @returns {Object} the row as a row of rowBox(): the actor stands where the Stream shows the agent, the item is
   * its one line and the whole entry holds its payload and, for a row about a card, the button
   * that opens it. An actor that is an agent opens that agent, in the whole entry by the keyboard too.
   */
  function auditRow(row) {
    const broken = audit.broken === row.seq;
    const tone = broken ? "bad" : "neutral";
    const actor = (look) => (people()[agentKey(row.actor)] ? agentLink(row.actor, false, null, look) : h("span", {class: "agent-link audit-actor"}, revealed(row.actor)));
    const flaw = () => (broken ? h("span", {class: "audit-broken-mark", role: "img", ...named("Chain broken here", `Row ${row.seq} does not match the chain: it or the row before it was altered`)}, icon("bi-exclamation-octagon")) : null);
    const whole = () => {
      let payload = row.payload;
      try {
        payload = JSON.stringify(JSON.parse(row.payload), null, 2);
      } catch {
        payload = row.payload;
      }
      return [h("div", {class: "audit-meta row-meta"}, icon("bi-journal-text"), h("span", {class: "audit-when"}, stampOf(row.ts).toLocaleString()), pill(row.kind, tone),
        actor(), h("code", {class: "audit-item"}, revealed(row.item)), flaw(), auditOpens(row)),
      h("pre", {class: "audit-payload", "aria-label": `Payload of row ${row.seq}`}, revealedLines(payload))];
    };
    return {key: String(row.seq), ts: row.ts, who: row.actor, name: row.actor, to: "", stamp: broken ? "broken" : "", text: revealed(row.item), waiting: false, alarm: broken,
      sig: () => JSON.stringify([row, broken]), owner: () => actor({px: ROW_FACE}), sender: () => actor({px: ROW_FACE}),
      tag: () => [pill(row.kind, tone), flaw()], whole, attrs: {class: `audit-row row-stacked${broken ? " broken" : ""}`, "data-seq": String(row.seq), "data-kind": row.kind}, dress: (node) => node};
  }

  /**
   * @param {boolean} [paged] true from the box itself: a page turn, a pick or another size.
   */
  function drawAudit(paged) {
    if (!audit.dom) {
      return;
    }
    if (!paged) {
      auditChoices(audit.dom.kind, audit.kinds, audit.kind, "Every kind");
      auditChoices(audit.dom.actor, audit.actors, audit.actor, "Every actor");
      audit.dom.warn.hidden = audit.broken === null;
      audit.dom.warn.textContent = audit.broken === null ? "" : `The hash chain breaks at row ${audit.broken}: that row or the one before it was altered.`;
      audit.dom.more.hidden = audit.next === null;
    }
    const to = audit.rows.length ? audit.rows[0].ts : 0;
    drawRowBox(audit.dom.box, audit.rows.map(auditRow), {polled: false, fresh: !paged, range: [audit.rows.length ? Math.min(audit.rows[audit.rows.length - 1].ts, to - 1) : to, to], note: audit.dom.more, mark: String(audit.next)});
  }

  /**
   * @returns {HTMLElement} Stream → Audit: the Stream sub-tabs, the hub's append-only audit rows newest first in the
   * six views of rowBox(), filters by kind and actor, a search, a warning on a broken hash chain and a button for
   * older rows in the foot; a row opens its payload.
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
    const box = rowBox("audit", {label: "Audit rows", list: "audit-list", pager: "audit", who: "Actor", empty: () => h("p", {class: "muted rows-none"}, "No audit rows match.")}, () => drawAudit(true));
    const views = rowSwitch(box, (attrs) => keyAttrs("audit-view", attrs), (attrs) => keyAttrs("audit-view-back", attrs));
    audit.dom = {kind, actor, box, warn: h("p", {class: "audit-warn", role: "alert", hidden: true}),
      more: h("button", {type: "button", class: "btn small icon-only audit-more", hidden: true, "aria-label": "Older rows", "data-tip": "Older rows: load the next page", on: {click: () => fetchAudit(true)}}, icon("bi-clock-history"))};
    if (audit.rows.length) {
      queueMicrotask(() => drawAudit());
    }
    window.setTimeout(refetch, 0);
    return h("section", {class: "rows-screen audit-tab", "data-panel": "stream/audit", "aria-label": "Audit"},
      PageBar.tools("audit", boxHead("Audit", "filters stream-head", h("div", {class: "toolbar audit-filters", role: "toolbar", "aria-label": "Audit filters"}, kind, actor, search), views.node)),
      audit.dom.warn, h("div", {class: "rows-screen-list"}, box.root));
  }
