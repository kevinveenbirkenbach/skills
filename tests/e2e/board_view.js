() => {
  const all = (selector) => [...document.querySelectorAll(selector)];
  const one = (selector) => document.querySelector(selector);
  const text = (node) => (node ? node.textContent.trim() : null);
  const card = (task) => all("#main .kanban-card").find((node) => text(node.querySelector(".task-id")) === task);
  const column = (id) => one(`#main .kanban-head [data-column="${id}"]`);
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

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
  };

  const oneLine = (node) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    return new Set([...range.getClientRects()].map((rect) => Math.round(rect.top))).size === 1;
  };

  const columns = () => Object.fromEntries(all("#main .kanban-head .task-column").map((node) => [node.dataset.column, {folded: node.dataset.folded === "true", name: text(node.querySelector(".column-name")), limit: text(node.querySelector(".column-limit")), over: node.querySelector(".column-limit").dataset.over === "true"}]));

  const frame = () => {
    const board = one("#main .kanban-scroll").getBoundingClientRect();
    const heads = all("#main .kanban-head .task-column");
    return {cards: all("#main .kanban-card").length, above: board.top - one(".top").getBoundingClientRect().bottom, below: one(".dock").getBoundingClientRect().top - board.bottom, sideways: document.documentElement.scrollWidth - innerWidth,
      scrolls: one("#main .kanban-scroll").scrollHeight - one("#main .kanban-scroll").clientHeight, broken: heads.filter((node) => !oneLine(node.querySelector(".column-name"))).length,
      lines: Math.max(...heads.map((node) => new Set([...node.children].map((part) => Math.round(part.getBoundingClientRect().top / 8))).size)),
      cut: all("#main .kanban-card").filter((node) => node.scrollWidth > node.clientWidth + 1).length};
  };

  const lanes = () => all("#main .kanban-lane").map((node) => [node.dataset.lane, node.dataset.open === "true", text(node.querySelector(".count"))]);
  const staged = () => all("#main .kanban-staged li").map(text);
  const toasts = () => all(".toast").map(text);
  const heads = () => all("#main .kanban-head [data-wip]").length;
  const focus = () => document.activeElement.dataset.focus || document.activeElement.className;

  const later = (seconds) => {
    const now = Date.now;
    Date.now = () => now() + seconds * 1000;
  };

  const answer = (path, body) => {
    const {fetch} = window;
    window.fetch = (url, ...rest) => (String(url).includes(path) ? Promise.resolve(Response.json(body)) : fetch(url, ...rest));
  };

  const opened = (task) => {
    const node = card(task);
    return node ? {open: node.dataset.open, facts: Object.fromEntries([...node.querySelectorAll(".card-facts dl > div")].map((pair) => [text(pair.querySelector("dt")), text(pair.querySelector("dd"))])), links: [...node.querySelectorAll(".card-links > *")].map(text),
      helpers: [...node.querySelectorAll(".helper-list li")].map(text), pending: node.dataset.pending || null, column: node.dataset.column, lane: node.dataset.lane, worker: node.querySelector(".worker-sign").dataset.worker, sign: text(node.querySelector(".worker-sign"))} : null;
  };

  function drag(task, lane, target) {
    const data = new DataTransfer();
    const send = (node, type) => node.dispatchEvent(new DragEvent(type, {bubbles: true, cancelable: true, dataTransfer: data}));
    const cell = one(`#main .kanban-cell[data-lane="${lane}"][data-column="${target}"]`);
    send(card(task), "dragstart");
    send(cell, "dragover");
    send(cell, "drop");
  }

  const press = async (node) => {
    node.click();
    await pause(400);
  };

  window.boardView = {all, answer, card, column, columns, drag, focus, frame, heads, lanes, later, one, opened, pause, press, settled, staged, text, toasts, until};
}
