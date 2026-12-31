async ({all}, {task, minute}) => {
  const card = () => all("#main .kanban-card").find((node) => node.dataset.task === task);
  const held = await need("the card on the board", card);
  await rest();
  held.focus();
  const before = document.activeElement === held;
  const now = Date.now;
  Date.now = () => now() + minute;
  window.dispatchEvent(new Event("focus"));
  await needWithin(20000, "the board drawn again", () => !held.isConnected && card());
  await rest();
  return {before, after: document.activeElement === card(), at: document.activeElement.tagName};
}
