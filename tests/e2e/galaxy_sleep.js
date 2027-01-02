(async () => {
  PAGE_HELPERS;
  const HIDDEN_MS = 5000;
  const CYCLE_MS = 60000;
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const count = () => ({frames: Number(screen().dataset.frames), reads: window.galaxyReads});
  const gone = (from, to) => ({frames: to.frames - from.frames, reads: to.reads - from.reads});
  const hide = (hidden) => {
    Object.defineProperty(document, "hidden", {configurable: true, get: () => hidden});
    document.dispatchEvent(new Event("visibilitychange"));
  };
  if (!(await until(() => screen() && screen().dataset.ready === "true" && Number(screen().dataset.frames) > 0, 20000))) {
    return {error: "the galaxy was not drawn"};
  }
  const before = count();
  hide(true);
  await painted(2);
  const slept = count();
  window.galaxyAhead = CYCLE_MS;
  await new Promise((resolve) => window.setTimeout(resolve, HIDDEN_MS));
  const asleep = gone(slept, count());
  const woken = count();
  hide(false);
  await until(() => window.galaxyReads > woken.reads && count().frames > woken.frames, 8000);
  return {before, asleep, awake: gone(woken, count())};
})()
