async ({all, text}) => {
  const front = () => document.querySelector("#main .match-deck > .match-card.front");
  const binds = () => [...new Set(all("#main .match-deck > .match-card.front, #main .match-deck-dot").map((node) => node.dataset.card))].filter((id) => id && id.startsWith("bind:"));
  const press = (key) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true}));
  await need("three Bind cards", () => binds().length === 3 && front() && front().querySelector(".match-bind-key"));
  await rest();
  const held = window.e2eHold("/api/match");
  const rejected = front().dataset.card;
  press("a");
  await need("the rejected card off the deck", () => binds().length === 2 && !binds().includes(rejected));
  await need("the next card in front", () => front() && front().dataset.card !== rejected && front().querySelector(".match-bind-signs"));
  const waiting = front().querySelector(".match-bind-signs").dataset.waiting;
  press("d");
  const left = await e2eWaits.until(() => !binds().length, 15000);
  held.free();
  await rest();
  return {waiting, signed: Boolean(left), toasts: all("#toasts .toast").map(text)};
}
