() => {
  const all = (selector, root) => [...(root || document).querySelectorAll(selector)];
  const one = (selector, root) => (root || document).querySelector(selector);
  const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : null);
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const cell = (lane) => one(`#main .kanban-cell[data-lane="${lane}"][data-column="backlog"]`);
  const seen = (node) => (node && node.getClientRects().length ? text(node) : null);
  const card = (id) => one(`#main [data-point="${id}"]`);

  async function until(holds) {
    const end = Date.now() + 15000;
    while (!holds() && Date.now() < end) {
      await pause(50);
    }
    return Boolean(holds());
  }

  const settled = async () => {
    await until(() => all("#main .kanban-card").length > 0);
    await pause(400);
    return true;
  };

  const boxed = (node) => (node.dataset.point ? node.dataset.point : node.dataset.group ? `${text(one(".backlog-group-name", node))}: ${text(one(".count", node))}` : node.classList.contains("backlog-note") ? "note" : null);
  const lane = (id) => all(":scope > li", cell(id)).map(boxed).filter(Boolean);
  const lanes = () => ({priority: lane("priority"), regular: lane("regular")});

  const turned = async (label) => {
    const turn = one(`.leaf-pager-turn[aria-label="${label}"]:not(:disabled)`, cell("regular"));
    if (turn) {
      turn.click();
      await pause(400);
    }
    return turn !== null;
  };

  const pages = async () => {
    const found = [lane("regular")];
    while (await turned("Next page")) {
      found.push(lane("regular"));
    }
    return found;
  };

  const back = async (id) => {
    while (!card(id) && await turned("Previous page")) {
      await pause(50);
    }
    return shown(id);
  };
  const cardsIn = (column) => all(`#main .kanban-cell[data-column="${column}"] .kanban-card`).map(text);
  const columns = () => all("#main .kanban-head .task-column").map((node) => node.dataset.column);

  const shown = (id) => {
    const node = card(id);
    const link = one("a.backlog-link", node);
    const tick = one('input[type="checkbox"]', node);
    const mark = one(".backlog-private", node);
    return {place: text(one(".backlog-place", node)), area: text(one(".backlog-area", node)), name: text(one(".task-id", node)), title: text(one(".backlog-link", node)), url: link && link.href, boxes: seen(one(".backlog-boxes", node)),
      tick: tick && [tick.checked, tick.getAttribute("aria-label")], mark: mark && [seen(mark), Boolean(one("use", mark)), mark.getAttribute("aria-label")]};
  };

  const note = () => ({text: text(one("#main .backlog-note")), tip: one("#main .backlog-note").dataset.tip, cut: one("#main .backlog-age").scrollWidth > one("#main .backlog-age").clientWidth + 1, stale: one("#main .backlog-note").dataset.stale, scanners: text(one('#main [data-number="scanners"] b')), failed: text(one('#main [data-number="failed"] b')), links: all("#main .backlog-note a").length});
  const room = () => ({sideways: document.documentElement.scrollWidth > innerWidth + 1, cut: all("#main .backlog-card, #main .backlog-group").filter((node) => node.scrollWidth > node.clientWidth + 1).length,
    outside: all("#main .backlog-card > *, #main .backlog-card .head-row > *").filter((node) => node.getClientRects().length && node.getBoundingClientRect().right > node.closest(".backlog-card").getBoundingClientRect().right + 1).length});

  const sheet = () => {
    const box = one("#sheet [data-round-send]").getBoundingClientRect();
    return {sideways: document.documentElement.scrollWidth > innerWidth + 1, cut: all("#sheet .backlog-round *").filter((node) => node.scrollWidth > node.clientWidth + 1 && node.clientWidth > 0).length, button: box.left >= 0 && box.right <= innerWidth && box.bottom <= innerHeight};
  };

  const drag = async (id, target) => {
    const data = new DataTransfer();
    const send = (node, type) => node.dispatchEvent(new DragEvent(type, {bubbles: true, cancelable: true, dataTransfer: data}));
    const node = target.startsWith("lane:") ? cell(target.slice(5)) : card(target);
    send(card(id), "dragstart");
    send(node, "dragover");
    send(node, "drop");
    await pause(700);
    return lanes();
  };

  const tick = async (id) => {
    one('input[type="checkbox"]', card(id)).click();
    await pause(200);
    return text(one("#main .backlog-bar [aria-live]"));
  };

  const click = async (selector) => {
    one(selector).click();
    await pause(500);
    return true;
  };

  const focus = (selector) => {
    one(selector).focus();
    return document.activeElement === one(selector);
  };

  const focused = () => document.activeElement.dataset.focus || text(document.activeElement);
  const round = () => (one("#sheet").hidden ? null : {title: text(one(".sheet-head .panel-title")), tasks: all("#sheet .backlog-task").map((node) => [text(one("strong", node)), all("li", node).map(text)]),
    facts: Object.fromEntries(all("#sheet .backlog-cost > div").map((node) => [node.dataset.fact, text(one("dd", node))])), send: text(one("#sheet [data-round-send]"))});
  const toasts = () => all(".toast").map(text);

  window.backlogView = {all, back, card, cardsIn, click, columns, drag, focus, focused, lanes, note, one, pages, pause, room, round, settled, sheet, shown, text, tick, toasts, until};
}
