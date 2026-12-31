async ({text}) => {
  const front = (kind) => document.querySelector(`#main .match-card.front[data-card^="${kind}:"]`);
  await need("the ask in front of the review", () => front("ask"));
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "s", bubbles: true, cancelable: true}));
  const told = await need("the words of the diff that did not load", () => document.querySelector("#main .match-diff-failed"));
  const words = text(told);
  const card = await e2eWaits.until(() => front("review") && front("review").querySelector(".match-file") && front("review"), 15000);
  return {words, loaded: Boolean(card), told: Boolean(document.querySelector("#main .match-diff-failed"))};
}
