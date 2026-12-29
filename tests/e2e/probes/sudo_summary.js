async ({all, sleep, text, until}, {card: id, accept, ready}) => {
  const front = () => document.querySelector("#main .match-deck > .match-card.front");
  const send = (type, name) => document.body.dispatchEvent(new KeyboardEvent(type, {key: name, bubbles: true, cancelable: true}));
  const tap = async (name) => {
    send("keydown", name);
    await sleep(60);
    send("keyup", name);
    await sleep(500);
  };
  const button = () => document.querySelector("#main .match-stack .match-actions .match-accept");
  const accepted = () => all(`#main .match-deck-token[data-card="${id}"][data-ring="accepted"]`).length;
  const token = await until(() => document.querySelector(`#main .match-deck-token[data-card="${id}"]`), 15000);
  if (!token) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  token.click();
  await until(() => front() && front().dataset.card === id, 8000);
  await sleep(300);
  await tap("e");
  for (let page = 0; page < 5 && front().dataset.summary !== "true"; page += 1) {
    await tap("d");
  }
  if (ready) {
    await tap("Tab");
  }
  const out = {summary: front().dataset.summary || null, ready: button().hasAttribute("data-ready")};
  send("keydown", accept);
  await sleep(300);
  out.holding = button().dataset.holding || null;
  send("keyup", accept);
  await sleep(1200);
  out.short = [front().dataset.card, accepted()];
  send("keydown", accept);
  await until(() => accepted() > 0, 2500);
  send("keyup", accept);
  await sleep(300);
  out.held = accepted();
  return out;
}
