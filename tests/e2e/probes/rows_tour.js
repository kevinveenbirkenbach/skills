(async (args, {all, text, until, rest, rowView, footPager, turnOf, rewound}) => {
  const edge = (node) => node.getBoundingClientRect();
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const turns = () => ["Previous page", "Next page"].map((label) => edge(document.querySelector(`#main .rows-foot .leaf-pager-turn[aria-label="${label}"]`))).map(({left, top}) => `${left.toFixed(1)} ${top.toFixed(1)}`).join(" | ");
  const walked = async (read) => {
    await rewound(footPager);
    await rest();
    read();
    while (turnOf(footPager(), "Next page")) {
      turnOf(footPager(), "Next page").click();
      await rest();
      read();
    }
  };
  const lineOf = () => {
    const head = all("#main [data-row] > .row-head").find((node) => node.querySelector(".row-to"));
    const frame = edge(head);
    const parts = {time: "time", face: ".agent-avatar", sender: ".agent-name", recipient: ".row-to", kind: ".row-kind", text: ".row-text"};
    return Object.entries(parts).filter(([, selector]) => {
      const part = head.querySelector(selector);
      const {top, bottom, width} = part ? edge(part) : {width: 0};
      return width > 0 && top >= frame.top - 1 && bottom <= frame.bottom + 1;
    }).map(([name]) => name);
  };
  const cardsOf = () => ({wide: all("#main .row-card").map((node) => edge(node).width), columns: all("#main .rows-cards > ol").length, room: edge(document.querySelector("#main .rows-cards")).width});
  const groupOf = async () => {
    const head = () => all("#main [data-group]").find((node) => node.dataset.group === args.group);
    const shown = text(head().querySelector(".row-head > .row-text"));
    head().click();
    await rest();
    return {newest: shown, first: text(document.querySelector("#main .rows-body [data-row] > .row-head > .row-text"))};
  };
  const found = {switched: all("#page-tools .row-switch button").map((node) => [node.getAttribute("aria-label"), (node.dataset.tip || node.title || "").split("\n")[0]]), places: {}};
  for (const view of args.views) {
    await rowView(view);
    await rest();
    if (footPager()) {
      const seen = [];
      await walked(() => seen.push(turns()));
      found.places[view] = {pages: seen.length, stood: [...new Set(seen)]};
      await rewound(footPager);
      await rest();
    }
    if (view === "lines") {
      found.line = args.stream ? lineOf() : null;
    }
    if (view === "cards") {
      found.cards = cardsOf();
    }
    if (view === "grouped" && args.group) {
      found.group = await groupOf();
    }
    if (view === "columns") {
      found.columns = [];
      await walked(() => found.columns.push(...all("#main .rows-column").map((node) => Number(node.querySelector("[data-row] time").dataset.ts))));
    }
  }
  return found;
})
