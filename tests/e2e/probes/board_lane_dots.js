(async (args, {all, name, rest, text, until}) => {
  const dots = () => all('#main .leaf-pager[data-pager^="board-lanes:"] .leaf-pager-dot');
  const counter = (lane) => Number.parseInt(text(lane.querySelector(".lane-toggle .count")), 10);
  const scrolls = (node) => node.scrollHeight > node.clientHeight + 1;
  const edges = (node) => node.getBoundingClientRect();
  const cut = () => {
    const pager = edges(dots()[0].closest(".leaf-pager"));
    return all("#main .kanban-lane").filter((lane) => edges(lane).bottom > pager.top + 1).length + (pager.bottom > innerHeight + 1 ? 1 : 0);
  };
  if (!(await until(() => dots().length > 1, 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const pages = [];
  for (let at = 0; at < dots().length; at += 1) {
    dots()[at].click();
    await until(() => dots()[at].getAttribute("aria-current") === "page", 4000);
    await rest();
    pages.push({
      dot: name(dots()[at]),
      lanes: all("#main .kanban-lane").map((lane) => [lane.dataset.lane, counter(lane)]),
      heads: Object.fromEntries(boardHeads().map((head) => [head.dataset.column, headCount(head)]).filter(([, count]) => count)),
      cut: cut(),
      drawn: Object.fromEntries(all("#main .kanban-lane").map((lane) => [lane.dataset.lane, all(".kanban-card", lane).length])),
      scrolls: [document.documentElement, document.getElementById("main"), ...all("#main .kanban-scroll")].some(scrolls),
      wide: document.documentElement.scrollWidth > innerWidth + 1,
    });
  }
  return {pages, tasks: await boardTasks()};
})
