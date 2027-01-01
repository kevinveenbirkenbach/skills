(async (args, {all, until, rest, rowView, pickView}) => {
  const box = () => document.querySelector("#main .rows-box");
  const found = {};
  for (const [sub, view] of args.picks) {
    await pickView("stream", sub);
    await until(() => box() && (box().dataset.rows === "audit") === (sub === "audit"), 8000);
    await rest();
    if (view) {
      await rowView(view);
      await rest();
    }
    found[sub] = [box().dataset.view, ...all("#page-tools .row-switch [aria-pressed=true]").map((node) => node.dataset.view)];
  }
  return found;
})
