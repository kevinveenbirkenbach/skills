async (args, {all, card, releasing, sleep, text, until}) => {
  if (!(await until(releasing, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  await sleep(300);
  document.querySelector("#main .match-release").click();
  const told = () => all(".toast").map(text).filter((words) => words.includes("back on the deck"));
  const settled = args.returns ? () => told().length && card() : () => !card();
  const done = Boolean(await until(settled, 15000));
  return {done, told: told()};
};
