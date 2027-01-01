async ({all, sleep, text, until}, {left, session, key}) => {
  const front = () => document.querySelector("#main .match-card.front");
  const frame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  const press = async (index) => {
    window.__pad.buttons[index] = {pressed: true, value: 1};
    await frame();
    await frame();
    window.__pad.buttons[index] = {pressed: false, value: 0};
    await sleep(80);
  };
  if (!(await until(() => front() && front().dataset.card === `ask:${left}`, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await fetch("/api/asks/ran", {method: "POST", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify({call_key: key, session})});
  const stack = document.querySelector("#main .match-stack");
  while (!stack.inert) {
    await frame();
  }
  await until(() => front() && front().dataset.card !== `ask:${left}`, 900);
  const inside = stack.inert;
  const next = front().dataset.card;
  await press(1);
  await sleep(500);
  return {inside, next, front: front() ? front().dataset.card : null, sheets: all(".sheet-box").map(text), toasts: all(".toast").map(text)};
}
