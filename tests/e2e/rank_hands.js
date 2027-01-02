(async () => {
  PAGE_HELPERS;
  const what = "@WHAT@";
  const reads = {
    ranks: async () => {
      await until(() => document.querySelector(".circle-ranks [data-rank]"), 10000);
      return {ranks: all(".circle-ranks li").map((node) => text(node.querySelector("span"))), focus: document.activeElement.dataset.rankStep || "", locked: document.querySelector("[data-rank-sign]").disabled};
    },
    toast: async () => ({toast: await until(() => all("#toasts .toast").map(text).find((line) => line.includes("@NAME@")), 15000)}),
    warned: async () => {
      const box = await until(() => document.querySelector("#toasts [data-late-jobs]"), 15000);
      const inside = box && box.getBoundingClientRect();
      return {title: box && text(box.querySelector(".notice-title")), lines: box && all("[data-late]", box).map((node) => text(node.querySelector("span"))), count: all("#toasts [data-late-jobs]").length, fits: Boolean(box) && inside.left >= 0 && inside.right <= innerWidth && inside.bottom <= innerHeight};
    },
    place: async () => {
      const term = await until(() => all("#sheet dt").find((node) => text(node) === "Place"), 10000);
      return {place: term && text(term.nextElementSibling), facts: all("#sheet dt").map(text)};
    },
  };
  return {...(await reads[what]()), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()
