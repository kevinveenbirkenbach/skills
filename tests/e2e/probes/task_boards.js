async (args) => {
  const main = () => document.getElementById("main");
  const list = () => document.querySelector("#main .task-gaps");
  if (args.page === "list") {
    if (!(await untilPaged(list, 10000))) {
      return {error: text(main())};
    }
    list().open = true;
    const gaps = all("[data-gap-agent]", list()).map(text);
    all("#main .task-list button.linkish").find((button) => text(button).includes(args.task)).click();
    const sheet = await until(() => document.querySelector(".task-package"), 6000);
    const link = sheet ? sheet.querySelector("a[data-package]") : null;
    await sleep(400);
    return {gaps, shown: sheet ? text(sheet) : "", link: link ? [link.href, link.target, link.rel] : null, wide: document.documentElement.scrollWidth > window.innerWidth + 1};
  }
  const card = () => document.querySelector("#main .task-boards");
  const shown = () => card() && card().getClientRects().length > 0;
  const opened = async () => {
    await until(card, 10000);
    for (let turns = 0; turns < 20 && !shown(); turns += 1) {
      const next = document.querySelector('#main [data-pager="rules/circles"] [aria-label="Next page"]:not(:disabled)');
      if (!next) {
        break;
      }
      next.click();
      await sleep(80);
    }
    return shown();
  };
  if (!(await opened())) {
    return {error: text(main())};
  }
  const field = (name) => card().querySelector(`[data-task-board="${name}"]`);
  const told = (words) => until(() => all("#toasts .toast").some((box) => text(box).includes(words)), 10000);
  const pick = async (name, value, words) => {
    const node = await until(() => field(name), 6000);
    node.value = value;
    node.dispatchEvent(new Event("change", {bubbles: true}));
    return words ? told(words) : true;
  };
  const before = {on: field("on").checked, parts: all("h4", card()).map(text)};
  if (args.fill) {
    field("on").click();
    await told("Large tasks go to OpenProject");
    await pick("circle:core-tests", "5", "Core and tests: Hub");
    await pick("size", "13", "Large from complexity 13");
    await pick("rule-project", "6", "");
    field("rule-add").click();
    await told("One more line for Store and interface");
    await pick("change:0", "allow", "All agents in Store and interface: change is allow");
    await sleep(800);
  }
  await until(() => field("circle:core-tests"), 8000);
  await opened();
  const part = card();
  part.scrollIntoView({block: "center"});
  const box = part.getBoundingClientRect();
  return {
    before, circles: all('[data-task-board^="circle:"]', part).map((node) => [node.dataset.taskBoard.slice(7), node.value]), size: field("size").value,
    rules: all("[data-task-rule]", part).map((row) => [row.dataset.taskRule, ...all("select", row).map((node) => node.value)]), problem: text(part.querySelector(".task-problem")),
    inside: box.width > 0 && box.height > 0 && box.left >= -1 && box.right <= window.innerWidth + 1, wide: document.documentElement.scrollWidth > window.innerWidth + 1,
  };
}
