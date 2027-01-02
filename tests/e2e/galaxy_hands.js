(async () => {
  PAGE_HELPERS;
  const [what, given] = ASKED_HERE;
  const screen = () => document.querySelector("#main .harbour-galaxy");
  const spot = (id) => document.querySelector(`#main .galaxy-spot[data-id="${CSS.escape(id)}"]`);
  const TURNS = 60;
  const field = () => document.querySelector("[data-harbour-new-pier]");
  const add = () => document.querySelector(".harbour-new-pier button[type=submit]");
  const stage = () => document.querySelector("#main .galaxy-stage");
  const middle = (node) => {
    const box = node.getBoundingClientRect();
    return [box.x + box.width / 2, box.y + box.height / 2];
  };
  const wheel = ([clientX, clientY], deltaY) => stage().dispatchEvent(new WheelEvent("wheel", {clientX, clientY, deltaY, bubbles: true, cancelable: true}));
  const out = (hand) => (hand === "mouse" ? wheel(middle(stage()), 100) : stage().dispatchEvent(new KeyboardEvent("keydown", {key: "-", bubbles: true, cancelable: true})));
  const covered = (node) => document.elementFromPoint(...middle(node)) !== node;
  const still = async (id) => {
    const at = () => spot(id) && [spot(id).hidden, spot(id).style.transform, screen().dataset.level].join();
    let before = null;
    for (let turn = 0; turn < TURNS && (before === null || before !== at()); turn += 1) {
      before = at();
      await painted(6);
    }
  };
  const seen = async (id) => {
    await until(() => spot(id), 20000);
    await still(id);
    for (let turn = 0; turn < TURNS && spot(id).hidden; turn += 1) {
      out(given.hand);
      await painted(2);
    }
    for (let turn = 0; turn < TURNS && given.hand === "mouse" && covered(spot(id)); turn += 1) {
      wheel(middle(spot(id)), -100);
      await painted(2);
    }
    await still(id);
    return spot(id).hidden ? null : spot(id).getAttribute("aria-label");
  };
  const reads = {
    ready: async () => {
      await until(() => screen() && screen().dataset.ready === "true", 20000);
      return {ready: screen() && screen().dataset.ready, label: await seen(given.id)};
    },
    spot: async () => ({label: await seen(given.id), drawn: window.galaxyDrawn.filter(([id]) => id === given.id).map(([, parts]) => parts).at(-1) || null}),
    menu: async () => {
      const row = await until(() => all(".ctx-menu .ctx-item").find((node) => node.getClientRects().length && node.querySelector(".ctx-label").textContent === given.label), 6000);
      all("[data-e2e-pick]").forEach((node) => node.removeAttribute("data-e2e-pick"));
      if (row) {
        row.dataset.e2ePick = "";
      }
      return {labels: all(".ctx-menu .ctx-item").filter((node) => node.dataset.scope === "harbour").map((node) => node.querySelector(".ctx-label").textContent)};
    },
    form: async () => {
      await until(() => field() && document.activeElement === field(), 6000);
      if (given.clear) {
        field().select();
      }
      return {value: field().value, refused: add().disabled, why: text(document.querySelector(".harbour-pier-why"))};
    },
    added: async () => {
      const toast = await until(() => all("#toasts .toast").map(text).find((words) => words.includes("operator row added")), 15000);
      await until(() => !field(), 15000);
      return {toast, sheets: all("#sheet:not([hidden])").length};
    },
    sheet: async () => {
      const sheet = await until(() => document.querySelector("#sheet:not([hidden])"), 8000);
      return {title: sheet ? text(sheet.querySelector(".sheet-head h2")) : null, tasks: all("[data-agent-task] option:not([disabled])").map((node) => node.value), body: sheet ? text(sheet) : ""};
    },
  };
  return {...(await reads[what]()), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()
