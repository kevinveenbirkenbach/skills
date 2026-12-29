(async (args, {all, card, pick, screenShown, sleep, text, until}) => {
  const polls = () => performance.getEntriesByType("resource").filter((entry) => entry.name.endsWith("/api/match")).length;
  const token = (id) => document.querySelector(`#main .match-deck-token[data-card="${CSS.escape(id)}"]`);
  const pulses = (node) => all(".avatar .is-working", node).map((pulse) => getComputedStyle(pulse).animationName);
  const head = () => card().querySelector(".match-who");
  const rect = (node) => {
    const box = node.getBoundingClientRect();
    return [box.left, box.top, box.width, box.height].map((value) => Math.round(value * 100) / 100);
  };
  await screenShown(8000);
  if (!(await until(() => card() && token(args.busy) && token(args.idle), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await pick(args.idle);
  const found = {idle: {token: pulses(token(args.idle)), head: pulses(head()), label: token(args.idle).getAttribute("aria-label")}};
  await pick(args.busy);
  found.busy = {token: pulses(token(args.busy)), head: pulses(head()), label: token(args.busy).getAttribute("aria-label"), other: pulses(token(args.idle))};
  await sleep(900);
  const watched = [head(), token(args.busy)].flatMap((holder) => {
    const avatar = holder.querySelector(".avatar");
    return [avatar, avatar.parentElement, holder, holder.previousElementSibling, holder.nextElementSibling, holder.parentElement].filter(Boolean);
  });
  const first = watched.map(rect);
  const shadows = new Set();
  found.drift = [];
  const end = performance.now() + args.beat;
  while (performance.now() < end) {
    watched.forEach((node, at) => {
      if (node.isConnected && rect(node).some((value, key) => value !== first[at][key])) {
        found.drift.push([node.className, first[at], rect(node)]);
      }
    });
    all("#main .avatar .is-working").forEach((pulse) => shadows.add(getComputedStyle(pulse).boxShadow));
    all("#main .avatar").filter((avatar) => avatar.querySelector(".is-working")).forEach((avatar) => shadows.add(getComputedStyle(avatar).boxShadow));
    await new Promise((done) => requestAnimationFrame(done));
  }
  found.drift = found.drift.slice(0, 3);
  found.shadows = [...shadows].filter((shadow) => shadow !== "none");
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  if (!args.ends) {
    return found;
  }
  const running = async () => (await (await fetch("/api/match?probe")).json()).cards.find((one) => one.id === args.busy).running;
  while (await running()) {
    await sleep(100);
  }
  const seen = polls();
  found.stopped = Boolean(await until(() => !all("#main .avatar .is-working").length, 30000));
  found.polls = polls() - seen;
  return found;
})
