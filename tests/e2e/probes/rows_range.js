(async (args, {all, until, rest, rowView}) => {
  await rowView("timeline");
  const marks = () => all("#main .rows-mark").map((node) => {
    const [mark, track] = [node, node.parentElement].map((one) => one.getBoundingClientRect());
    return {ts: Number(node.dataset.mark.split("/")[0]), x: mark.left - track.left, reach: track.width - mark.width};
  });
  const shown = async () => {
    await rest();
    return {now: Date.now() / 1000, marks: marks()};
  };
  await until(() => marks().length > 3, 12000);
  const found = [await shown()];
  for (const key of args.keys) {
    const before = JSON.stringify(marks());
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
    await until(() => JSON.stringify(marks()) !== before, 8000);
    found.push(await shown());
  }
  return found;
})
