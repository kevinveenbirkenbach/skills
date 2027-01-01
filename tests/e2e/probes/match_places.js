async (args, {all, card, text, until}) => {
  const front = () => (card() && card().dataset.card === args.card ? card() : null);
  if (!(await until(front, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await seeFiles();
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "d", bubbles: true, cancelable: true}));
  const release = await until(() => document.querySelector("#main .match-release:not([disabled])"), 4000);
  if (!release) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const shown = [];
  const watcher = new MutationObserver(() => {
    const node = document.querySelector(".match-places");
    if (node && !node.hidden) {
      shown.push(text(node));
    }
  });
  watcher.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
  release.click();
  const refused = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Not started")), 20000);
  await until(front, 8000);
  watcher.disconnect();
  const found = {waits: shown[0] || null, refused: refused || null};
  const why = await until(() => front() && front().querySelector(".match-refused"), 8000);
  found.why = why ? text(why) : null;
  found.left = await until(() => document.querySelector(".match-places").hidden, 4000);
  found.rows = all("#main .match-decision").length;
  found.overview = Boolean(document.querySelector("#main .match-release-card"));
  found.wide = document.documentElement.scrollWidth > window.innerWidth + 1;
  return found;
}
