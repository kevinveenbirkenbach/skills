  /**
   * @param {Object[]} items staleRequests().
   * @returns {HTMLElement|null} one collapsed line naming how many stale requests wait and the count per kind; opened it
   * takes its share of the height and lists them in place, page by page (drawStale()), with select all and Delete N.
   * Null without any.
   */
  function staleFooter(items) {
    if (!items.length) {
      return null;
    }
    const words = BEHIND_FOOTER.map((kind) => [kind, items.filter((item) => item.request === kind).length]).filter(([, count]) => count).map(([kind, count]) => `${count} ${kind}`).join(" · ");
    return h("details", {class: "card stale-footer", "data-key": "stale-footer", open: triage.footer, on: {toggle: (event) => {
      triage.footer = event.currentTarget.open;
      drawStale(items);
    }}}, h("summary", {title: `Expired and stale requests: ${words}; open to select and delete them`}, `${items.length} stale ${items.length === 1 ? "request" : "requests"}`, h("span", {class: "muted"}, ` · ${words}`)),
    triagePicker(TRIAGE_FOOTER, items), h("ol", {class: "stale-list"}), h("div", {class: "stale-foot"}));
  }

  /**
   * @param {Object[]} items the stale requests the open footer of the Stream lists.
   * Fills the footer's list with as many of them as its height holds and its foot with their pager (roomPage()).
   */
  function drawStale(items) {
    const foot = stream.dom && stream.dom.footer;
    if (!foot || !foot.open || !foot.isConnected) {
      return;
    }
    const made = stream.dom.stale && stream.dom.stale.foot === foot ? stream.dom.stale.rows : new Map();
    stream.dom.stale = {foot, rows: made};
    const row = (item) => made.get(keyOf(item)) || made.set(keyOf(item), h("li", {class: `entry k-${item.kind}`, "data-ref": keyOf(item), "data-request": item.request},
      h("div", {class: "msg-meta"}, when(item.ts), pill(ITEM_LABELS[item.kind], KIND_TONES[item.kind]), pill(item.request, REQUEST_TONES[item.request]), item.agent ? agentNow(item.agent, (name) => agentLink(name)) : null),
      (strange(item.agent) ? asWritten : h)("p", {class: "text stale-title"}, revealed(item.title)))).get(keyOf(item));
    const paged = roomPage({key: "stale-requests", boxes: [foot.querySelector(".stale-list")], count: items.length, gap: ROW_GAP, show: -1, redraw: () => drawStale(items), keyOf: (at) => keyOf(items[at]), idOf: (at) => keyOf(items[at]), node: (at) => row(items[at])});
    footFilled(foot.querySelector(".stale-foot"), () => (paged.pager ? [paged.pager] : []), foot.querySelector("summary"));
  }
