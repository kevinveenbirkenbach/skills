(async (args, {all, screenShown, until}) => {
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const menu = () => document.querySelector('select[aria-label="Galaxy quality"]');
  const shown = () => ({choice: menu().value, quality: screen().dataset.quality});
  await screenShown(8000);
  const ready = await until(() => screen() && screen().dataset.ready !== "false" && screen().dataset.ready, 20000);
  if (ready !== "true") {
    return {error: `galaxy not ready: ${ready}`};
  }
  const opened = shown();
  const time = await until(() => [document.querySelector(".galaxy-frame-time").textContent].find((words) => words !== "no frame yet"), 10000);
  const found = {opened, offered: all("option", menu()).map((option) => option.value), renderer: document.querySelector(".galaxy-renderer").textContent, time, chosen: []};
  for (const choice of args.choices) {
    menu().value = choice;
    menu().dispatchEvent(new Event("change", {bubbles: true}));
    found.chosen.push(shown());
  }
  return found;
})
