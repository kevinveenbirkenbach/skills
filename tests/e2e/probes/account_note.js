async (args) => {
  const box = () => document.querySelector("#main .res-accounts");
  const cell = () => box() && box().querySelector(`tr[data-account="${args.id}"] [data-cell="note"]`);
  const button = () => cell() && cell().querySelector("button");
  const acts = {
    look: () => null,
    click: () => button().click(),
    leave: async () => {
      location.hash = "tasks/board";
      await until(() => !box(), 15000);
      const left = document.documentElement.outerHTML.includes(args.part);
      location.hash = "resources";
      return left;
    },
  };
  if (!(await until(button, 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  const left = await acts[args.act]();
  const settled = Boolean(await until(() => button() && cell().textContent.includes(args.part) === args.shown, 15000));
  button().scrollIntoView({block: "center", inline: "center"});
  return {
    settled, left, told: all("#toasts .toast").map(text), text: text(cell()), label: button().getAttribute("aria-label"), focus: document.activeElement === button(), editing: cell().hasAttribute("data-editing"),
    page: document.documentElement.outerHTML.includes(args.part), wide: document.documentElement.scrollWidth > innerWidth + 1, violations: window.e2eViolations || null,
  };
}
