(async () => {
  HELPERS;
  const styled = (node, name) => (node ? getComputedStyle(node)[name] : null);
  const at = async (hash, selector) => {
    location.hash = hash;
    await until(() => document.querySelector(`#main ${selector}`), 8000);
    await rest();
    return all(`#main ${selector}`);
  };
  const rows = await at("tasks/queue", '[data-group="reviews"] tbody tr');
  const reviews = {agents: rows.map((row) => text(row.querySelector('[data-column="agent"]'))), borders: styled(document.querySelector('#main [data-group="reviews"] table'), "borderCollapse")};
  const why = await at("tasks/operator", "details.inbox-failed tr td:last-child");
  const failed = why.map((cell) => cell.textContent.trim()).join(", ");
  const [head] = await at("tasks/board", '[data-focus="column:backlog"]');
  if (head && !document.querySelector("#main [data-point]")) {
    head.click();
  }
  const areas = await at("tasks/board", "[data-point] .backlog-area");
  return {reviews, failed, backlog: {areas: areas.map((node) => node.textContent), most: styled(areas[0], "maxWidth")}, loads: performance.getEntriesByType("navigation").length};
})()
