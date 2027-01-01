async (args) => {
  const shown = (node) => node.getClientRects().length > 0;
  const form = () => document.querySelector("#main form.routing-form");
  if (!(await until(() => form() && form().querySelector('[data-package-level="every package"]'), 8000))) {
    return {error: `no levels on the page: ${text(document.getElementById("main"))}`};
  }
  const rows = () => all("[data-package-level]", form()).map((row) => ({
    level: row.dataset.packageLevel, numbers: all("input[type=number]", row).map((field) => field.value),
    calls: row.querySelector("fieldset").disabled ? null : all("fieldset input:checked", row).map((field) => field.name.split("-")[2]),
  }));
  const before = rows();
  const add = (label, name) => {
    const field = form().querySelector(`input[aria-label="New ${label}"]`);
    field.value = name;
    form().querySelector(`button[aria-label="Add ${label}"]`).click();
  };
  if (args.fill) {
    add("repository", "o/r");
    add("order", "walle-tv");
    const row = (level) => form().querySelector(`[data-package-level="${level}"]`);
    row("every package").querySelector("[name^=package-keep_days]").value = "9";
    row("o/r").querySelector("[name^=package-answers]").value = "1";
    row("walle-tv").querySelector("[name^=package-own]").click();
    row("walle-tv").querySelector("[name^=package-calls-merged]").click();
  }
  for (let turns = 0; turns < 30 && !shown(form().querySelector("[data-package-level]")); turns += 1) {
    const next = document.querySelector(`#main [data-pager="rules/routing${shown(form()) ? "/form" : ""}"] [aria-label="Next page"]:not(:disabled)`);
    if (!next) {
      break;
    }
    next.click();
    await sleep(60);
  }
  const visible = shown(form().querySelector("[data-package-level]"));
  if (args.fill) {
    form().requestSubmit();
    if (!(await until(() => all("#toasts .toast").some((box) => text(box).includes("Routing saved")), 15000))) {
      return {error: `not saved: ${all("#toasts .toast").map(text).join(" ")}`};
    }
    await sleep(500);
  }
  return {before, after: rows(), visible, wide: document.documentElement.scrollWidth > window.innerWidth + 1};
}
