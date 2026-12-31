(async (args, {all, card, key, screenShown, sleep, text, until}) => {
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const accept = () => document.querySelector("#main .match-stack .match-actions .match-accept");
  const page = () => Number(card().dataset.page);
  const look = async () => {
    key("c");
    await until(() => card().dataset.summary === "true" && accept(), 4000);
    await sleep(300);
    const found = {disabled: accept().disabled, tip: accept().dataset.tip, label: accept().getAttribute("aria-label")};
    key("c");
    await until(() => card().dataset.summary !== "true", 4000);
    return found;
  };
  key("e");
  await until(() => card() && card().dataset.focus === "true", 8000);
  const files = all(".match-focus-stream > .match-file", card()).length;
  const seen = (at) => until(() => {
    const marks = all(".match-focus-stream .file-seen", card());
    return at < marks.length && marks[at].dataset.seen === "seen";
  }, 4000);
  await seen(0);
  for (let at = 1; at < files - 1; at += 1) {
    key("s");
    await until(() => page() === at, 4000);
    await seen(at);
  }
  key("x");
  await sleep(300);
  const verdicts = all(".match-dot", card()).map((dot) => dot.dataset.verdict);
  const swept = {verdicts, ...(await look())};
  key("s");
  await until(() => page() === files - 1, 4000);
  await seen(files - 1);
  return {files, swept, opened: await look()};
})
