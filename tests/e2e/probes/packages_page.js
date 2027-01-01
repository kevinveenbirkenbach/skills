async (args) => {
  const panel = () => document.querySelector("#main .packages-panel");
  const rows = (name) => all(`[data-${name}]`, panel()).map((node) => [node.dataset[name], text(node.querySelector(".pill"))]);
  if (!(await until(() => panel() && panel().querySelector("[data-topic]"), 8000))) {
    return {error: `no package on the page: ${text(document.getElementById("main"))}`};
  }
  const main = document.getElementById("main");
  const seen = {standing: [], refused: [], sections: {}, scrolls: [], elements: 0};
  const looked = async (name) => {
    if (!(await until(() => main.scrollHeight <= main.clientHeight + 1, 3000))) {
      seen.scrolls.push(name);
    }
    seen.elements += panel().querySelectorAll("b, script, img, a[href*='evil.example']").length;
  };
  const next = () => panel().querySelector('[data-pager="artifacts/packages"] [aria-label="Next page"]:not(:disabled)');
  for (;;) {
    await looked("list");
    seen.standing.push(...rows("topic"));
    seen.refused.push(...rows("refused"));
    if (!next()) {
      break;
    }
    next().click();
  }
  const opened = async (topic) => {
    for (let turns = 0; turns < 9 && !panel().querySelector(`[data-topic="${topic}"]`); turns += 1) {
      (next() || panel().querySelector('[aria-label="Previous page"]')).click();
    }
    panel().querySelector(`[data-topic="${topic}"] .package-turn`).click();
    return Boolean(await until(() => panel().querySelector("[data-held], .leaf-pager-dot"), 8000));
  };
  const redrawn = async (before) => {
    document.querySelector('[data-shortcut="artifacts-reload"]').click();
    return until(() => [panel().querySelector("textarea")].find((field) => field && field !== before), 8000);
  };
  const stays = async (typed) => {
    const real = window.fetch;
    window.fetch = async (url, ...rest) => {
      const answer = await real(url, ...rest);
      if (!String(url).endsWith("/api/packages")) {
        return answer;
      }
      const data = await answer.json();
      data.packages.forEach((row) => Object.assign(row, {version: row.version + 1, fingerprint: "f".repeat(64)}));
      return new Response(JSON.stringify(data), {status: answer.status, headers: {"Content-Type": "application/json"}});
    };
    const drawn = await redrawn(panel().querySelector("textarea"));
    window.fetch = real;
    const kept = Boolean(drawn) && drawn.value === typed;
    return Boolean(await redrawn(drawn)) && kept;
  };
  const dot = (name) => panel().querySelector(`.leaf-pager-dot[aria-label="${name}"]`);
  for (const topic of args.topics) {
    while (next()) {
      next().click();
    }
    while (panel().querySelector('[data-pager="artifacts/packages"] [aria-label="Previous page"]:not(:disabled)')) {
      panel().querySelector('[aria-label="Previous page"]').click();
    }
    if (!(await opened(topic))) {
      return {error: `${topic} did not open: ${text(panel())}`};
    }
    seen.sections[topic] = {held: text(panel().querySelector("[data-held]")), focus: document.activeElement.hasAttribute("data-back")};
    for (const name of all(".leaf-pager-dot", panel()).map((node) => node.getAttribute("aria-label"))) {
      dot(name).click();
      await looked(`${topic} ${name}`);
      const shown = panel().querySelector(`section[aria-label="${name}"]`);
      seen.sections[topic][name] = {text: text(shown), lights: all(".package-light", shown).map((node) => node.dataset.tone), links: all("a", shown).map((node) => node.href)};
    }
    if (topic !== args.topics.at(-1) || args.page === "") {
      panel().querySelector("[data-back]").click();
    }
  }
  if (args.page) {
    dot(args.page).click();
  }
  if (args.tell) {
    const field = panel().querySelector("textarea");
    field.value = args.tell;
    field.dispatchEvent(new Event("input", {bubbles: true}));
    seen.kept = await stays(args.tell);
    panel().querySelector("[data-tell]").click();
    seen.told = Boolean(await until(() => all("#toasts .toast").some((box) => text(box).includes(": sent")), 15000));
    panel().querySelector("[data-back]").click();
    panel().querySelector('[data-answers="stop"]').click();
    seen.stopped = Boolean(await until(() => panel().querySelector('[data-answers="go"]'), 8000));
  }
  seen.wide = document.documentElement.scrollWidth > window.innerWidth + 1;
  return seen;
}
