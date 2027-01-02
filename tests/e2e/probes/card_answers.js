async ({all, sleep, text, until, screenShown, inboxShown, card, pick, seeFiles}, {stage, id, press, next}) => {
  const row = () => document.querySelector(`#main [data-ref="${id}"]`);
  const offered = (scope, word) => Boolean(all(`button[aria-label^="${word}"]`, scope).find((node) => !node.disabled));
  const steps = {
    async match() {
      if (!(await screenShown(8000)) || !(await pick(id))) {
        return {error: text(document.getElementById("main")).slice(0, 300)};
      }
      await seeFiles();
      return {front: card().dataset.card, files: all(".match-file", card()).map((file) => file.dataset.path), loading: Boolean(card().querySelector('.match-diff-state[data-state="loading"]')), approve: offered(document.querySelector("#main .match-actions"), "Accept"), why: text(card().querySelector(".match-undrawn")), cloud: text(card().querySelector(".match-cloud-lenses")), wide: document.documentElement.scrollWidth > innerWidth + 1};
    },
    async list() {
      if (!(await screenShown(8000)) || !(await inboxShown(row, 8000))) {
        return {error: text(document.getElementById("main")).slice(0, 300)};
      }
      const drawn = () => all(".diff-file", row());
      await until(() => drawn().length, 4000);
      for (const file of drawn().map((entry) => entry.querySelector("details")).filter((entry) => entry && !entry.open)) {
        file.querySelector("summary").click();
        await sleep(200);
      }
      return {files: drawn().map((file) => file.dataset.path), loading: false, approve: offered(row(), "Grant"), why: text(row().querySelector(".item-blocked"))};
    },
    async sheet() {
      return {sheet: Boolean(await until(() => document.querySelector(".match-feedback-reject"), 4000))};
    },
    async release() {
      return {release: Boolean(await until(() => card() && card().classList.contains("match-release-card"), 8000))};
    },
    async gone() {
      return {gone: Boolean(await until(() => !document.querySelector(`#main [data-card="${id}"], #main [data-ref="${id}"]`), 15000)), toasts: all(".toast").map(text)};
    },
  };
  const found = await steps[stage]();
  if (!next) {
    return found;
  }
  const button = () => all(next).find((node) => !node.disabled && node.getClientRects().length);
  if (!(await until(button, 4000))) {
    return {...found, missing: next, tips: all(next).map((node) => node.dataset.tip || node.title)};
  }
  button().scrollIntoView({block: "nearest"});
  const middle = () => {
    const box = button().getBoundingClientRect();
    return [Math.round(box.left + box.width / 2), Math.round(box.top + box.height / 2)];
  };
  await sleep(300);
  const free = Boolean(await until(() => button() && button().contains(document.elementFromPoint(...middle())), 4000));
  const at = middle();
  if (press) {
    button().click();
  }
  return {...found, at, free};
}
