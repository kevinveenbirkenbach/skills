async (args) => {
  await screenShown(8000);
  await ViewStore.update("home.pins", () => [{kind: "panel", id: args.panel, w: 6, h: 5}]);
  location.hash = "#home";
  const rows = () => all("#main .home-tile li[data-topic]");
  if (!(await until(() => rows().length > 0, 8000))) {
    return {error: `no package on the tile: ${text(document.getElementById("main"))}`};
  }
  const found = rows().map((row) => [row.dataset.topic, text(row.querySelector(".pill"))]);
  const wide = document.documentElement.scrollWidth > innerWidth + 1;
  const opened = [];
  for (const [topic] of found) {
    location.hash = "#home";
    const row = await until(() => rows().find((one) => one.dataset.topic === topic), 8000);
    row.querySelector("a").click();
    const head = await until(() => document.querySelector(`#main [data-panel="${args.panel}"] .package-ways h2`), 8000);
    opened.push([topic, text(head)]);
  }
  return {found, opened, wide};
}
