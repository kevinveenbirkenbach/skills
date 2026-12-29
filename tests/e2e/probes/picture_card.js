async (args, {all, sleep, text, until}) => {
  const shown = () => all(".match-card.front .picture-frame[data-state=shown] img").filter((node) => node.naturalWidth > 0);
  if (!(await until(() => shown().length === args.count, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400), states: all(".picture-frame").map((node) => node.dataset.state)};
  }
  const card = document.querySelector(".match-card.front");
  const press = (key) => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
  const sheet = () => document.querySelector("#sheet:not([hidden]) .picture-view");
  const large = () => all("#sheet .picture-large .picture-frame[data-state=shown] img").map((node) => node.alt);
  const boxes = (nodes) => nodes.map((node) => node.getBoundingClientRect());
  const within = (nodes) => boxes(nodes).every((box) => box.width > 0 && box.height > 0 && box.left >= -1 && box.right <= innerWidth + 1);
  const rows = all(".option-pictured", card).map((row) => ({option: text(row.querySelector("strong")), pictures: all("img", row).map((node) => [node.alt, node.naturalWidth, node.naturalHeight])}));
  const small = {rows, card: all(".options > .pictures img", card).map((node) => node.alt), within: within(all(".picture-thumb", card)), names: all(".picture-thumb", card).map((node) => node.getAttribute("aria-label")),
    outside: all("img", card).filter((node) => !node.src.startsWith("blob:")).length, wide: document.documentElement.scrollWidth > innerWidth + 1};
  const other = card.querySelector(".option.other textarea");
  other.value = args.typed;
  other.dispatchEvent(new Event("input", {bubbles: true}));
  document.activeElement.blur();
  press("z");
  if (!(await until(() => sheet() && large().length === 1, 5000))) {
    return {error: "the key z opened no large picture", small};
  }
  await sleep(300);
  const seen = [large()];
  for (const key of args.keys) {
    press(key);
    await sleep(150);
    await until(() => large().length === all("#sheet .picture-large").length, 3000);
    seen.push(large());
  }
  const paired = {boxes: boxes(all("#sheet .picture-large .picture-frame")).map((box) => [Math.round(box.left), Math.round(box.top)]), within: within(all("#sheet .picture-large .picture-frame"))};
  if (args.stays) {
    return {small, seen, paired};
  }
  press("Escape");
  const closed = Boolean(await until(() => !sheet(), 3000));
  const focus = document.activeElement ? document.activeElement.dataset.picture || "" : "";
  const kept = document.querySelector(".match-card.front .option.other textarea").value;
  all(".match-card.front .picture-thumb").at(-1).click();
  await until(() => sheet() && large().length === 1, 3000);
  const clicked = large();
  press("Escape");
  await until(() => !sheet(), 3000);
  return {small, seen, paired, closed, focus, kept, clicked, decided: all(".match-card.front .option:not(.other)[aria-pressed=true]").map(text)};
};
