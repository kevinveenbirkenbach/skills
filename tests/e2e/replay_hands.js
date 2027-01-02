(async () => {
  PAGE_HELPERS;
  const [what, given] = ASKED_HERE;
  const spot = (id) => document.querySelector(`#main .harbour-spot[data-entity="${CSS.escape(id)}"]`);
  const bar = (selector) => document.querySelector(`#main .harbour-replay ${selector}`);
  const reads = {
    ready: async () => ({spot: Boolean(await until(() => spot(given.id) && !spot(given.id).hidden, 25000))}),
    clock: async () => {
      await until(() => (text(bar("output")) === "Live") === given.live, 6000);
      const at = Number(bar('input[type="range"]').value);
      return {shown: text(bar("output")), at, hour: new Date(at * 1000).toTimeString().slice(0, 5), now: Date.now() / 1000, off: [bar('[aria-label="One minute on"]').disabled, bar('[aria-label="Live"]').disabled]};
    },
    menu: async () => {
      const rows = () => all('.ctx-menu:not([hidden]) [role="menuitem"][data-scope="harbour"]');
      await until(() => rows().length, 6000);
      const row = rows().find((node) => text(node.querySelector(".ctx-label")).startsWith(given.label));
      all("[data-e2e-pick]").forEach((node) => node.removeAttribute("data-e2e-pick"));
      if (row) {
        row.dataset.e2ePick = "";
      }
      return {rows: rows().filter((node) => !text(node.querySelector(".ctx-label")).startsWith("Harbour: ")).map((node) => [text(node.querySelector(".ctx-label")), node.getAttribute("aria-disabled"), node.title])};
    },
    told: async () => {
      const toast = await until(() => all("#toasts .toast").map(text).find((words) => words.includes("Nothing changed")), 6000);
      await until(() => !all("#toasts .toast").length, 15000);
      return {toast, left: all("#toasts .toast").length, sent: window.harbourSent.filter((one) => !/^\/api\/(ui|view|client)/.test(one.path)).map((one) => one.path)};
    },
  };
  return {...(await reads[what]()), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()
