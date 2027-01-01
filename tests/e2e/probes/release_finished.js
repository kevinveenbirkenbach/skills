(async ({mark, notice}, {all, card, key, screenShown, text, until}) => {
  const front = () => (card() ? card().dataset.card : null);
  const release = () => document.querySelector("#main .match-release");
  await screenShown(8000);
  await until(card, 8000);
  const decided = [];
  for (let left = 4; left > 0 && front() && front() !== "release"; left -= 1) {
    const id = front();
    key("d");
    decided.push(id);
    await until(() => front() && front() !== id, 3000);
  }
  if (!release()) {
    return {error: `no release card: ${front()}`, decided};
  }
  const before = new Set(all("#toasts .toast"));
  await fetch("/api/match/opened", {method: "POST", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify({record: [], ask: [mark]})});
  release().click();
  const told = () => all("#toasts .toast").filter((node) => !before.has(node)).map(text);
  await until(() => told().some((line) => line.includes(notice)) && told().length > 1, 15000);
  await until(() => !document.querySelector("#main .match-decision"), 8000);
  return {decided, told: told(), left: all("#main .match-decision").map((row) => row.dataset.card)};
})
