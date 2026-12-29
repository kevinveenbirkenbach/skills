async ({all, sleep, text, until}, {ask, session, key}) => {
  const card = () => document.querySelector(`#main .match-card.front[data-card="ask:${ask}"]`);
  const accept = () => document.querySelector("#main .match-actions .match-accept");
  const reject = () => document.querySelector("#main .match-actions .match-reject");
  if (!(await until(() => card() && accept(), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const shown = {why: text(card().querySelector(".match-undrawn")), accept: accept().disabled, tip: accept().dataset.tip, reject: reject().disabled};
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "d", bubbles: true}));
  document.body.dispatchEvent(new KeyboardEvent("keyup", {key: "d", bubbles: true}));
  await sleep(600);
  const toasts = all(".toast").map(text);
  const stays = Boolean(card());
  const answer = await fetch("/api/asks/ran", {method: "POST", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify({call_key: key, session})});
  const left = await until(() => !card(), 15000);
  return {...shown, toasts, stays, status: answer.status, left};
}
