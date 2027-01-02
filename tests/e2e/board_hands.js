(async () => {
  PAGE_HELPERS;
  const [what, given] = ASKED_HERE;
  const shown = (selector) => all(selector).find((node) => node.getClientRects().length);
  const put = (select, value) => {
    if (select.value !== value) {
      select.value = value;
      select.dispatchEvent(new Event("change", {bubbles: true}));
    }
  };
  const line = () => text(shown("[data-task-target]"));
  const reads = {
    boards: async () => {
      const find = () => shown(`[data-task-board="circle:${given.circle}"]`);
      await until(() => find() && find().options.length > 2, 10000);
      if (given.pick) {
        put(find(), given.pick);
      }
      await until(() => all("#toasts .toast").map(text).some((words) => words.includes(given.toast)), 15000);
      return {options: [...find().options].map(text), value: find().value, toasts: all("#toasts .toast").map(text)};
    },
    task: async () => {
      const form = await until(() => shown("form.person-task"), 10000);
      if (!form) {
        return {line: null};
      }
      Object.entries(given).forEach(([name, value]) => put(form.elements[name], value));
      return {line: line(), blocked: form.querySelector("button[type=submit]").disabled, circle: Boolean(form.elements.circle), text: form.elements.text.value};
    },
    made: async () => ({toast: await until(() => all("#toasts .toast").map(text).find((words) => words.startsWith("Signed:")), 15000)}),
    cards: async () => {
      await until(() => all(".source-card").length >= given.cards, 15000);
      return {cards: all(".source-card").map((card) => [card.dataset.sourceTask, text(card.querySelector(".pill")), card.getAttribute("draggable") === "true"]).sort()};
    },
    menu: async () => {
      const further = shown('[aria-label="OpenProject instances"]');
      const held = further.querySelector("[data-op-instance]");
      const rows = [...further.querySelectorAll(":scope > [aria-live] .op-command")].map(text);
      return {summary: text(held.querySelector("summary")), ticks: [...held.querySelectorAll("[data-op-pick]")].map((node) => node.dataset.opPick), pick: text(held.querySelector(".op-command")), rows};
    },
  };
  return {...(await reads[what]()), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()
