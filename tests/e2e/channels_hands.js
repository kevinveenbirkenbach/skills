(async () => {
  PAGE_HELPERS;
  const what = "@WHAT@";
  const main = document.getElementById("main");
  const shown = (selector) => all(selector).find((node) => node.getClientRects().length);
  const paged = async (key, read) => {
    const found = new Map();
    for (let left = 30; left > 0; left -= 1) {
      read().forEach((row) => found.set(JSON.stringify(row), row));
      const next = document.querySelector(`[data-pager^="${key}"] .leaf-pager-turn[aria-label="Next page"]:not(:disabled)`);
      if (!next) {
        break;
      }
      next.click();
      await sleep(150);
    }
    return [...found.values()];
  };
  const reads = {
    made: async () => {
      const card = await until(() => all("[data-channel]").find((node) => text(node.querySelector("h3")).startsWith("@NAME@")), 10000);
      return {reach: card && all("[data-reaches], [data-misses]", card).map(text), toast: all("#toasts .toast").map(text)};
    },
    picked: async () => {
      const select = await until(() => all("select").find((node) => [...node.options].some((option) => text(option) === "Channel: @NAME@")), 10000);
      const option = select && [...select.options].find((entry) => text(entry) === "Channel: @NAME@");
      if (option && select.value !== option.value) {
        select.value = option.value;
        select.dispatchEvent(new Event("change", {bubbles: true}));
      }
      return {status: text(document.querySelector(".composer-status"))};
    },
    sent: async () => ({toast: await until(() => all("#toasts .toast").map(text).find((line) => line.includes("Message to the channel @NAME@")), 15000)}),
    thread: async () => {
      await until(() => shown("[data-thread]"), 10000);
      return {
        problems: all('[data-thread] .pill[data-tone="bad"]').map(text), rows: await paged("thread:", () => all("[data-thread] [data-recipient]").map((node) => [node.dataset.recipient, node.dataset.way, ...all("[data-mark]", node).map((mark) => mark.dataset.state)])),
        answers: await paged("answers:", () => all("[data-thread] [data-answer-of]").map((node) => [node.dataset.answerOf, text(node.querySelector("p:last-child"))])),
      };
    },
    mirrored: async () => ({rows: (await until(() => shown("[data-mirror]"), 10000)) && all("[data-mirrored]").map(text)}),
    unmirrored: async () => ({gone: Boolean(await until(() => !document.querySelector("[data-mirror]"), 10000))}),
  };
  return {...(await reads[what]()), wide: document.documentElement.scrollWidth > innerWidth + 1, page: text(main.querySelector(".leaf-pager-dot[aria-current], .leaf-pager-dot[aria-selected=true]"))};
})()
