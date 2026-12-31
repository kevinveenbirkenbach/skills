(async ({ref, pull}, {card, pick, text, until}) => {
  await until(card, 20000);
  if (!(await pick(ref))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const line = () => document.querySelector(`#main .match-card.front .live-checks-line[data-pull="${pull}"]`);
  const read = async () => {
    const done = await until(() => line() && line().dataset.fresh === "true", 20000);
    return {done: Boolean(done), counts: [...line().querySelectorAll(".live-checks-count")].map(text), time: text(line().querySelector(".live-checks-time"))};
  };
  const away = async () => {
    location.hash = "#tasks/table";
    await until(() => !document.querySelector("#main .match-card"), 10000);
    const said = [];
    const watch = new MutationObserver(() => line() && said.push(text(line().querySelector(".live-checks-time"))));
    watch.observe(document.getElementById("main"), {childList: true, subtree: true, characterData: true});
    location.hash = "#tasks/match";
    await until(() => said.length, 20000);
    watch.disconnect();
    return said[0];
  };
  const first = await read();
  const waiting = await away();
  const second = await read();
  await away();
  await until(() => text(line().querySelector(".live-checks-time")).includes("HTTP"), 20000);
  const box = line().getBoundingClientRect();
  return {first, waiting, second, third: text(line().querySelector(".live-checks-time")), kept: [...line().querySelectorAll(".live-checks-count")].map(text), link: line().querySelector("a").getAttribute("href"), right: box.right <= innerWidth, wide: document.documentElement.scrollWidth > innerWidth + 1};
});
