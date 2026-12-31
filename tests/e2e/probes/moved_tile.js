async () => {
  const child = window.open(`${location.pathname}?moved#home`, "moved", "width=1200,height=700");
  const tiles = () => [...child.document.querySelectorAll("#main .home-tile")];
  const order = () => tiles().map((tile) => tile.dataset.pin);
  const again = () => child.performance.getEntriesByType("navigation").some((entry) => entry.type === "reload");
  const soon = async (what, check) => {
    for (let left = 100; left > 0; left -= 1) {
      if (child && check()) {
        return;
      }
      await sleep(100);
    }
    throw new Error(`${what} did not come within 10 s`);
  };
  await soon("the tiles of Home", () => tiles().length > 1);
  const before = order();
  tiles()[0].dispatchEvent(new child.KeyboardEvent("keydown", {key: "ArrowRight", bubbles: true, cancelable: true}));
  const moved = order();
  child.location.reload();
  await soon("the tiles of the page loaded again", () => again() && tiles().length > 1);
  await soon("the order of the tiles", () => String(order()) === String(moved)).catch(() => null);
  const after = order();
  child.close();
  return {before, moved, after};
}
