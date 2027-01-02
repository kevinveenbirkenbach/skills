(async (args, {all, card, need, painted, sample, waits}) => {
  const order = all("#main .queue-tab .queue-cards > .queue-card").map((node) => node.dataset.job);
  const pair = () => [args.finished, order[order.indexOf(args.finished) + 1]].map((id) => card(id) || document.createElement("i"));
  const working = card(args.finished).classList.contains("is-working");
  const [[, still]] = await sample(pair, 0);
  await fetch(args.finish, {cache: "no-store"}).catch(() => null);
  const leaving = () => document.querySelector(`#main .queue-cards [data-job="${args.finished}"].is-leaving`);
  if (!(await waits.untilTurned(leaving, args.within, () => painted(1)))) {
    return {error: "the finished card does not leave", order};
  }
  const rows = [];
  if (!(await waits.untilTurned(() => !card(args.finished), args.within, async () => rows.push(...await sample(pair, 0))))) {
    return {error: "the finished card stays in the row", order};
  }
  await need("the next card at rest", () => card(order[order.indexOf(args.finished) + 1]));
  const [[, rested]] = await sample(pair, 0);
  const left = rows.map(([ghost]) => ghost).filter(Boolean);
  return {working, still, rested, next: rows.map(([, next]) => next).filter(Boolean).map((next) => next.x), start: left[0], end: left.at(-1), leftmost: Math.min(...left.map((ghost) => ghost.x)), tops: new Set([still, rested, ...left].map((one) => Math.round(one.top))).size};
})
