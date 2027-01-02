(async ({hash}, {all, sleep, until}) => {
  const panel = () => document.querySelector("#dock-filter details#task-filter");
  const tools = document.getElementById("page-tools");
  const rest = async () => {
    await sleep(300);
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  };
  const look = () => {
    const box = panel().querySelector(".funnel-box").getBoundingClientRect();
    return {open: panel().open, left: Math.round(box.left), right: Math.round(box.right), button: Math.round(panel().getBoundingClientRect().left), room: innerWidth};
  };
  location.hash = hash;
  if (!(await until(() => panel() && panel().getClientRects().length, 8000))) {
    return {error: "no filter in the bar"};
  }
  tools.style.cssText = "flex: 0 0 0px; overflow: hidden";
  await rest();
  panel().querySelector("summary").click();
  await until(() => panel().querySelector(".funnel-cat"), 4000);
  await rest();
  const narrow = look();
  tools.style.cssText = "flex: 0 0 52rem; overflow: hidden";
  await rest();
  const wide = look();
  tools.style.cssText = "flex: 0 0 0px; overflow: hidden";
  await rest();
  return {narrow, wide, again: look(), funnels: all("details.funnel").length};
});
