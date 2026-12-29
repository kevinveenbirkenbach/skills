async ({all, text, until}) => {
  const stack = () => document.querySelector("#main .match-stack");
  const tokens = () => all("#main .match-deck-strip .match-deck-token").length;
  if (!(await until(() => tokens() > 1, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const flip = () => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "F", code: "KeyF", shiftKey: true, bubbles: true, cancelable: true}));
  const normal = tokens();
  flip();
  await until(() => stack().dataset.wide === "true", 4000);
  flip();
  const full = Boolean(await until(() => stack().dataset.full === "true" && !stack().inert, 4000));
  await until(() => tokens() > normal, 2000);
  const rail = document.querySelector("#main .match-deck-strip");
  return {normal, full, every: tokens(), scrolls: rail.scrollHeight > rail.clientHeight};
}
