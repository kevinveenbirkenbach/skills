async (args, {all, card, releasing, screenShown, sleep, text, until}) => {
  await screenShown(8000);
  const frames = () => all(".match-card.front .picture-frame");
  const states = () => frames().map((node) => node.dataset.state);
  const drawn = () => all(".match-card.front .picture-frame[data-state=shown] img").every((node) => node.naturalWidth > 0);
  if (!(await until(() => JSON.stringify(states()) === JSON.stringify(args.states) && drawn(), 15000))) {
    return {error: `${JSON.stringify(states())} ${text(document.getElementById("main")).slice(0, 400)}`};
  }
  const words = frames().filter((node) => node.dataset.state === "failed").map(text);
  all(".match-card.front .option-pictured .option").find((node) => text(node.querySelector("strong")) === args.choice).click();
  const ready = Boolean(await until(releasing, 6000));
  await sleep(300);
  return {words, ready};
};
