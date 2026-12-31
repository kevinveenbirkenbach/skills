(async (args, {all, text, until, rest, rowView, footPager, rewound, viewKeys, openTaskMenu}) => {
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const keysOf = async (view) => {
    await rowView(view);
    await rest();
    await rewound(footPager);
    return [...await viewKeys(view)].sort();
  };
  const loaded = await keysOf("lines");
  if (args.picked) {
    const menu = await openTaskMenu("task-filter", "view");
    const chips = () => all('.funnel-pane[data-cat="view"]:not([data-idle]) .stream-filters [aria-label="Kinds"] .chip', menu);
    const chip = (label) => chips().find((node) => text(node) === label);
    const press = async (label) => {
      chip(label).click();
      await rest();
    };
    if (chip(args.picked.kind).getAttribute("aria-pressed") !== "true") {
      await press(args.picked.kind);
    }
    for (const label of chips().filter((node) => node.getAttribute("aria-pressed") === "true").map(text).filter((one) => one !== args.picked.kind)) {
      await press(label);
    }
    const custom = menu.querySelector('.funnel-pane[data-cat="view"]:not([data-idle]) .stream-filters .custom');
    const local = (seconds) => new Date((seconds - new Date(seconds * 1000).getTimezoneOffset() * 60) * 1000).toISOString().slice(0, 19);
    custom.querySelector('[aria-label="From"]').value = local(args.picked.since);
    custom.querySelector('[aria-label="To"]').value = local(Date.now() / 1000 + 60);
    custom.querySelector("button").click();
    await rest();
    menu.open = false;
    await rest();
  }
  const field = document.querySelector('[data-history="stream-search"]');
  field.value = args.query;
  const asked = performance.getEntriesByType("resource").length;
  field.dispatchEvent(new InputEvent("input", {bubbles: true}));
  const answered = () => performance.getEntriesByType("resource").slice(asked).some((entry) => entry.name.includes("/api/events?") && entry.name.includes("q="));
  if (!(await until(answered, 8000))) {
    return {error: "the search asked the hub for nothing"};
  }
  await rest();
  const found = {loaded};
  for (const view of args.views) {
    found[view] = await keysOf(view);
  }
  return found;
})
