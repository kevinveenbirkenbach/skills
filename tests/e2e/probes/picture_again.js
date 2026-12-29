async (args, {all, card, releasing, screenShown, sleep, text, until}) => {
  await screenShown(8000);
  const frames = () => all(".match-card.front .picture-frame");
  const wanted = () => frames().find((node) => node.dataset.text === args.wanted);
  if (!(await until(() => frames().length === args.count && frames().every((node) => node.dataset.state !== "loading"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const before = wanted().dataset.state;
  wanted().closest("button").click();
  const large = await until(() => document.querySelector("#sheet .picture-large .picture-frame[data-state=shown]"), 5000);
  document.querySelector("#sheet .picture-view").dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  await sleep(300);
  const after = wanted().dataset.state;
  all(".match-card.front .option-pictured .option").find((node) => text(node.querySelector("strong")) === args.choice).click();
  await until(releasing, 6000);
  await sleep(300);
  document.querySelector("#main .match-release").click();
  return {before, large: large ? large.dataset.state : "", after, gone: Boolean(await until(() => !card(), 15000)), toasts: all(".toast").map(text)};
};
