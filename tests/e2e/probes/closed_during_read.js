async ({all}, {card, stop}) => {
  const shown = () => all("#main .match-card, #main .match-deck-dot").some((node) => node.dataset.card === card);
  const counts = () => performance.getEntriesByType("resource").filter((entry) => entry.name.endsWith("/api/match/closed")).length;
  await window.e2eHeld.taken;
  await need("the first count of the closed cards", counts);
  const answer = await fetch("/api/asks/ran", {method: "POST", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify(stop)});
  const before = counts();
  await need("the count after the card closed", () => counts() > before + 1);
  window.e2eHeld.free();
  await need("the deck of the answer that was held", () => document.querySelector("#main .match-card.front"));
  const gone = await e2eWaits.until(() => !shown(), 4000);
  return {status: answer.status, gone: Boolean(gone)};
}
