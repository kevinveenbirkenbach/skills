(async () => {
  PAGE_HELPERS;
  const what = "@WHAT@";
  const wide = () => document.documentElement.scrollWidth > window.innerWidth;
  const agreed = () => until(() => all("#toasts .toast").some((box) => text(box).includes("its console says how it ended")), 15000);
  if (what === "days") {
    const found = await until(() => document.querySelector(".days-table [data-agent-open]"), 8000);
    return found ? {rows: all(".days-table tbody tr").map((row) => all("th, td", row).map(text)), wide: wide()} : {error: text(document.getElementById("main"))};
  }
  if (what === "opened") {
    return (await until(() => document.querySelector('.agent-tab[data-tab="settings"]'), 8000)) ? {} : {error: "no dialog"};
  }
  if (what === "pane" || what === "signed") {
    const pane = await until(() => document.querySelector(".agent-line .line-field") && document.querySelector(".agent-line"), 8000);
    if (!pane || pane.hidden) {
      return {error: "no settings in the dialog"};
    }
    if (what === "signed" && !(await agreed())) {
      return {error: "the hub took no change"};
    }
    return {size: pane.querySelector('input[type="range"]').getAttribute("aria-valuetext"), cost: text(pane.querySelector("[data-line-cost]")), beaten: all("[data-beaten]", pane).map(text), held: pane.contains(document.activeElement), inside: document.querySelector(".popup-box").getBoundingClientRect().bottom <= window.innerHeight, wide: wide()};
  }
  const row = await until(() => document.querySelector('.lines-table tr[data-line="agent Ada"]'), 8000);
  if (!row) {
    return {error: text(document.getElementById("main"))};
  }
  if (what === "agreed" && !(await agreed())) {
    return {error: `the hub took no change: ${all("#toasts .toast").map(text).join(" ")}`};
  }
  const slider = document.querySelector('.lines-table tr[data-line="agent Ada"] input[type="range"]');
  const seen = {beaten: all(".lines-beaten [data-beaten]").map(text), size: slider.getAttribute("aria-valuetext"), wide: wide()};
  if (what !== "look") {
    return seen;
  }
  const main = document.getElementById("main");
  const fits = [];
  for (let page = 0; page < 30; page += 1) {
    fits.push(Boolean(await until(() => main.scrollHeight <= main.clientHeight, 3000)));
    const next = document.querySelector('[data-pager="rules/agents"] .leaf-pager-turn[aria-label="Next page"]');
    if (!next || next.disabled) {
      break;
    }
    next.click();
  }
  return {...seen, fits};
})()
