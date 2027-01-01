(async (args, {all, screenShown, until, rest}) => {
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const stage = () => document.querySelector("#main .galaxy-stage");
  const spot = (id) => document.querySelector(`#main .galaxy-spot[data-id="${CSS.escape(id)}"]`);
  const twice = (id) => spot(id).dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true}));
  const place = (id) => {
    const [box, frame] = [spot(id).getBoundingClientRect(), stage().getBoundingClientRect()];
    return [box.left + box.width / 2 - frame.left - frame.width / 2, box.top + box.height / 2 - frame.top - frame.height / 2];
  };
  const settled = async (id) => {
    let at = "";
    await until(() => {
      const [was, now] = [at, spot(id) && !spot(id).hidden ? place(id).join() : ""];
      at = now;
      return now && was === now;
    }, 8000);
    return place(id);
  };
  const ready = async () => {
    await screenShown(8000);
    return until(() => screen() && screen().dataset.ready === "true" && spot("citadel"), 20000);
  };
  const shown = () => ({level: screen().dataset.level, building: screen().dataset.building || ""});
  const landed = async () => {
    twice("citadel");
    return until(() => screen().dataset.level === "z2" && spot(args.room), 10000);
  };
  const out = () => {
    stage().dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true, shiftKey: true}));
    return until(() => screen().dataset.level === "z2" && spot(args.room), 8000);
  };
  if (!(await ready())) {
    return {error: "galaxy not ready"};
  }
  const first = {stored: args.kept.filter((name) => localStorage.getItem(name) !== null), level: screen().dataset.level, middle: await settled("citadel")};
  if (!(await landed())) {
    return {error: "no island after a double-click on the citadel", first};
  }
  const buildings = all('#main .galaxy-spot[data-kind="building"]').map((node) => [node.dataset.id, node.getAttribute("aria-label"), node.tagName === "BUTTON" || node.tabIndex >= 0]);
  twice(args.room);
  await until(() => screen().dataset.level === "z3" && !spot(args.room), 8000);
  const inside = {...shown(), objects: all("#main .galaxy-spot").map((node) => node.dataset.kind)};
  await out();
  const outside = {...shown(), aside: (await settled(args.room))[0]};
  const opened = {};
  for (const [id] of buildings) {
    if (!screen()) {
      location.hash = "#harbour/galaxy";
      if (!(await ready())) {
        return {error: `galaxy not ready again before ${id}`, opened};
      }
    }
    if (!spot(id) && !(await landed())) {
      return {error: `no island before ${id}`, opened};
    }
    spot(id).click();
    await until(() => !screen() || screen().dataset.level === "z3", 8000);
    opened[id] = screen() ? shown().building : location.hash;
    if (screen()) {
      await out();
    }
  }
  await rest();
  return {first, buildings, inside, outside, opened};
})
