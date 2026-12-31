async ({jobs}, {all, screenShown, text, until}) => {
  await screenShown(8000);
  await queuePage();
  const page = (selector) => document.querySelector(`${QUEUE_PAGE} ${selector}`);
  const mode = async (id) => {
    const button = await until(() => document.querySelector(`#main .queue-modes [data-mode="${id}"]`), 8000);
    if (button.getAttribute("aria-pressed") !== "true") {
      button.click();
    }
  };
  const shown = (selector) => all(`${QUEUE_PAGE} ${selector}`).filter((node) => node.getClientRects().length).map(text);
  const read = () => ({none: shown(".queue-none"), kept: shown(".queue-kept"), counts: shown(".queue-clock-counts").length, load: shown(".queue-clock-load").length});
  await mode("clock");
  await until(() => page(".queue-clock-ring") || page(".queue-none"), 8000);
  if (jobs) {
    await until(() => all(`${QUEUE_PAGE} .queue-clock-ring > li`).length === jobs, 8000);
  }
  const found = {ring: all(`${QUEUE_PAGE} .queue-clock-ring > li`).map((node) => node.dataset.job)};
  await until(() => shown(".queue-none").length || shown(".queue-kept").length, 4000);
  found.clock = read();
  await mode("row");
  await until(() => !page(".queue-clock-ring"), 8000);
  await until(() => shown(".queue-none").length || shown(".queue-card").length, 4000);
  return {...found, row: read(), cards: all(`${QUEUE_PAGE} .queue-card`).length, wide: document.documentElement.scrollWidth > innerWidth + 1};
}
