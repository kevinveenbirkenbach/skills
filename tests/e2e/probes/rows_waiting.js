(async (args, {all, name, text, until, rest, rowView, wholeEntry, footPager, turnOf, rewound}) => {
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const openNow = async () => {
    const answer = await (await fetch(`/api/events?from=${Math.floor(Date.now() / 1000) - 86400}&waiting=1&after=0`)).json();
    return answer.events.filter((entry) => !entry.ref.answered);
  };
  const seek = async (pagerOf, look) => {
    document.activeElement.blur();
    await rewound(pagerOf);
    await rest();
    for (let left = 60; left > 0 && !look() && turnOf(pagerOf(), "Next page"); left -= 1) {
      turnOf(pagerOf(), "Next page").click();
      await rest();
    }
    return look();
  };
  const rowIn = (root, key) => all("[data-row]", root).find((node) => node.dataset.row === key);
  const main = () => document.getElementById("main");
  const reached = {
    grouped: async ({key, who}) => {
      const head = await seek(footPager, () => all("#main [data-group]").find((node) => node.dataset.group === who));
      if (head.getAttribute("aria-expanded") !== "true") {
        head.click();
        await rest();
      }
      return seek(footPager, () => rowIn(main(), key));
    },
    columns: async ({key, who}) => {
      const column = () => all("#main .rows-column").find((node) => node.dataset.who === who);
      await seek(footPager, column);
      return seek(() => column().querySelector(".leaf-pager"), () => rowIn(column(), key));
    },
    timeline: async ({key, who}) => {
      const lane = await seek(footPager, () => all("#main .rows-lane").find((node) => node.dataset.who === who));
      const mark = all(".rows-mark", lane).find((node) => node.dataset.mark.split("\u0001").includes(key));
      if (mark.getAttribute("aria-pressed") !== "true") {
        mark.click();
        await rest();
      }
      const panel = () => document.querySelector("#main .rows-marked");
      return seek(() => panel().querySelector(".leaf-pager"), () => rowIn(panel(), key));
    },
  };
  const hit = (node) => {
    node.scrollIntoView({block: "nearest"});
    const {left, top, width, height} = node.getBoundingClientRect();
    const met = document.elementFromPoint(left + width / 2, top + height / 2);
    return Boolean(met) && node.contains(met);
  };
  const actionsIn = async (view, one) => {
    if (!(await (reached[view] || (({key}) => seek(footPager, () => rowIn(main(), key))))(one))) {
      return null;
    }
    const actionsOf = async () => {
      const whole = await wholeEntry(rowIn(main(), one.key));
      const actions = all("button", whole.querySelector(":scope > .row-whole") || whole).filter((node) => node.getClientRects().length);
      return actions.length ? actions : null;
    };
    await until(actionsOf, 8000);
    await rest();
    return actionsOf();
  };
  const oneOf = (entry) => ({key: `${entry.ts}/${entry.id}`, who: entry.session, kind: entry.kind, id: entry.id});
  const open = await openNow();
  if (args.presses) {
    const left = [];
    for (const [view, id, action] of args.presses) {
      await rowView(view);
      await rest();
      const actions = await actionsIn(view, oneOf(open.find((entry) => entry.id === id)));
      const button = (actions || []).find((node) => name(node) === action);
      if (!button || !hit(button)) {
        return {error: `${view} offers no ${action} for ${id}`};
      }
      button.click();
      const asks = async () => (await (await fetch("/api/state", {cache: "no-store"})).json()).inbox.some((item) => `${item.kind}:${item.id}` === id && !item.job);
      await until(async () => !(await asks()), 8000);
      left.push([view, action, await asks()]);
    }
    return left;
  }
  const waiting = [...new Set(open.map((entry) => entry.kind))].map((kind) => oneOf(open.find((entry) => entry.kind === kind)));
  const found = {};
  for (const view of args.views) {
    await rowView(view);
    await rest();
    for (const one of waiting) {
      const actions = await actionsIn(view, one);
      if (!actions) {
        return {error: `${view} never shows ${one.key}`};
      }
      found[one.key] = {kind: one.kind, ...found[one.key], [view]: actions.map((node) => [name(node), node.disabled ? "off" : hit(node) ? "in reach" : "covered"])};
    }
  }
  return found;
})
