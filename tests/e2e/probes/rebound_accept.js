(async (args, {card, key, screenShown, text, until, untilPaged, walkCard}) => {
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const front = () => card() && card().dataset.card;
  const done = (id) => document.querySelector(`#main .match-deck-done[data-card="${id}"]`);
  const walked = async () => {
    const id = await walkCard(args.pressed);
    await until(() => done(id), 3000);
    return {id, front: front(), ring: done(id) ? done(id).dataset.ring : null};
  };
  const before = await walked();
  location.hash = "#rules/keys";
  const row = await untilPaged(() => document.querySelector('#main .keymap-action[data-action="match-accept"]'), 15000);
  if (!row) {
    return {error: "no key row for accept"};
  }
  row.querySelector(".keymap-add").click();
  key(args.pressed);
  const bound = Boolean(await until(() => document.querySelector(`#main .keymap-action[data-action="match-accept"] .keymap-chip[data-key="${args.pressed}"]`), 4000));
  location.hash = "#tasks/match";
  await until(card, 8000);
  return {before, bound, after: await walked()};
})
