async ({all}, {from, to}) => {
  const card = (task) => all("#main .kanban-card").find((node) => node.dataset.task === task) || null;
  const marker = () => all("#main .kanban-edge").find((node) => node.dataset.from === from && node.dataset.to === to);
  const edge = await need("the marker of a card on another page of the board", marker);
  await rest();
  const hidden = !card(to);
  edge.focus();
  edge.click();
  await need("the page with the other card", () => card(to));
  await rest();
  return {hidden, at: document.activeElement.dataset.task || document.activeElement.tagName};
}
