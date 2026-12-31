async ({names}, {all, screenShown, text, until}) => {
  await screenShown(8000);
  const line = await until(() => document.querySelector(`${QUEUE_PAGE} .queue-busiest`), 15000);
  if (!line) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  await until(() => names.every((name) => text(line).includes(name)), 8000);
  const box = line.getBoundingClientRect();
  const found = {queue: text(line), jobs: all(`${QUEUE_PAGE} .queue-card`).length, buttons: all("button, a, input", line).length, inside: box.width > 0 && box.left >= 0 && box.right <= innerWidth + 1,
    wide: document.documentElement.scrollWidth > innerWidth + 1};
  location.hash = "#resources/machine";
  const panel = await until(() => all("#main *").find((node) => !node.childElementCount && text(node).startsWith("Outside the queue")), 15000);
  return {...found, machine: panel ? text(panel) : text(document.getElementById("main")).slice(0, 400)};
}
