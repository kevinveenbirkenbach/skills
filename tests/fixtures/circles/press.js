(async () => {
  PAGE_HELPERS;
  const panel = () => document.querySelector("#main .circles-panel");
  if (!(await until(() => panel() && panel().querySelector("[data-circle]"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const seen = {members: all("[data-kind=agents]", panel()).map((node) => node.dataset.member), climb: all("[data-climb]", panel()).map(text), released: all("[data-released]", panel()).length};
  const deeds = {
    join: () => {
      const form = panel().querySelector('[data-join="core"]');
      form.querySelector("input").value = "Cy";
      form.requestSubmit();
    },
    release: () => {
      panel().querySelector("[data-tick]").click();
      panel().querySelector("[data-release]").click();
    },
  };
  const deed = deeds["@WHAT@"];
  if (deed) {
    deed();
    if (!(await until(() => all("#toasts .toast").some((box) => text(box).includes("its console says how it ended")), 15000))) {
      return {error: `the hub took no change: ${all("#toasts .toast").map(text).join(" ")}`};
    }
  }
  const main = document.getElementById("main");
  const fits = {};
  for (const name of all('[data-pager="rules/circles"] .leaf-pager-dot').map((dot) => dot.getAttribute("aria-label"))) {
    document.querySelector(`[data-pager="rules/circles"] .leaf-pager-dot[aria-label="${name}"]`).click();
    fits[name] = Boolean(await until(() => main.scrollHeight <= main.clientHeight, 3000));
  }
  return {...seen, wide: document.documentElement.scrollWidth > window.innerWidth, fits};
})()
