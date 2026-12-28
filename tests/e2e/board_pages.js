const boardAll = (selector) => [...document.querySelectorAll(selector)];
const boardRest = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const boardTurn = (prefix, label) => document.querySelector(`#main .leaf-pager[data-pager^="${prefix}"] .leaf-pager-turn[aria-label="${label}"]:not(:disabled)`);
const laneTurn = (label) => boardTurn("board-lanes:", label);
const boardHeads = () => boardAll("#main .kanban-head .task-column");
const boardHead = (id) => boardHeads().find((node) => node.dataset.column === id);
const headCount = (node) => Number.parseInt(node.textContent.trim().slice(node.querySelector(".column-name").textContent.length), 10);
const openHeads = () => boardHeads().filter((node) => node.dataset.folded === "false").map((node) => node.dataset.column);
const shutHeads = () => boardHeads().filter((node) => node.dataset.folded === "true" && headCount(node) > 0).map((node) => node.dataset.column);

/**
 * @param {string} id a column whose name gets a click.
 * @returns {Promise} resolves once the board is drawn again.
 */
const flipHead = async (id) => {
  boardHead(id).querySelector(".column-fold").click();
  await boardRest(400);
};

/**
 * @returns {string} the next column with cards after the only open one, as a phone shows them one at a time; "" on a
 * board that shows more than one.
 */
const nextHead = () => {
  const open = openHeads();
  const shut = shutHeads();
  if (open.length !== 1 || !shut.length) {
    return "";
  }
  const order = boardHeads().map((node) => node.dataset.column);
  return shut.find((id) => order.indexOf(id) > order.indexOf(open[0])) || shut[0];
};

const boardRewind = async (prefix) => {
  for (let left = 30; left > 0 && boardTurn(prefix, "Previous page"); left -= 1) {
    boardTurn(prefix, "Previous page").click();
    await boardRest(80);
  }
};

const cellPagers = () => boardAll('#main .leaf-pager[data-pager^="board:"]').map((node) => node.dataset.pager);

/**
 * @returns {Promise} resolves once every drawn card is open in its place and the board stands still again.
 */
const openCards = async () => {
  const shut = boardAll('#main .kanban-card[data-open="false"]');
  shut.forEach((node) => node.click());
  await boardRest(shut.length ? 300 : 0);
};

/**
 * @param {string} selector a card's.
 * @param {string} label the words of a button of its opened part.
 */
const cardAction = (selector, label) => {
  const node = document.querySelector(selector);
  if (node.dataset.open === "false") {
    node.click();
  }
  [...document.querySelector(selector).querySelectorAll("button")].find((button) => button.textContent.trim() === label).click();
};

/**
 * @param {Function} read reads what the board draws.
 * @returns {Promise<Array>} what it read on every page of every cell of the drawn lanes.
 */
const cellPages = async (read) => {
  const back = cellPagers().filter((key) => boardTurn(key, "Previous page"));
  for (const key of back) {
    await boardRewind(key);
  }
  await boardRest(back.length ? 400 : 0);
  const reads = [await read()];
  for (const key of cellPagers()) {
    for (let left = 30; left > 0 && boardTurn(key, "Next page"); left -= 1) {
      boardTurn(key, "Next page").click();
      await boardRest(400);
      reads.push(await read());
    }
    await boardRewind(key);
  }
  return reads;
};

const lanePages = async (read) => {
  await boardRewind("board-lanes:");
  const pages = await cellPages(read);
  for (let left = 30; left > 0 && laneTurn("Next page"); left -= 1) {
    laneTurn("Next page").click();
    await boardRest(400);
    pages.push(...(await cellPages(read)));
  }
  await boardRewind("board-lanes:");
  return pages;
};

/**
 * @param {Function} read reads what the board draws.
 * @returns {Promise<Array>} what it read on every page, on a phone of every column with cards, which then shows the
 * first one again.
 */
const boardPages = async (read) => {
  const pages = await lanePages(read);
  const [front] = openHeads();
  for (const id of nextHead() ? shutHeads() : []) {
    await flipHead(id);
    pages.push(...(await lanePages(read)));
  }
  if (front && boardHead(front).dataset.folded === "true") {
    await flipHead(front);
  }
  return pages;
};

const boardTasks = async () => [...new Set((await boardPages(() => boardAll("#main .kanban-card").map((node) => node.dataset.task))).flat())].sort();

const pagerTurns = (label) => boardAll(`#main .leaf-pager .leaf-pager-turn[aria-label="${label}"]:not(:disabled)`);

/**
 * @param {Function} check returns what is looked for, once it is drawn.
 * @param {number} ms how long to look.
 * @returns {Promise} it, or null: every wait turns a page, and after the last one a phone opens its next column.
 */
const untilPaged = async (check, ms) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const found = check();
    if (found) {
      return found;
    }
    const [next] = pagerTurns("Next page");
    if (next) {
      next.click();
    } else {
      for (let left = 50; left > 0 && pagerTurns("Previous page").length; left -= 1) {
        pagerTurns("Previous page")[0].click();
      }
      const id = nextHead();
      await (id ? flipHead(id) : null);
    }
    await boardRest(200);
  }
  return null;
};
