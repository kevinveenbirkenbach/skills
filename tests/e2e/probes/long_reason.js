(async ({ref}, {card, pick, text, until}) => {
  await until(card, 20000);
  if (!(await pick(ref))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const reason = await until(() => card().querySelector(".match-reasons"), 5000);
  const line = parseFloat(getComputedStyle(reason).lineHeight);
  const found = {lines: reason.clientHeight / line, whole: reason.scrollHeight / line, last: text(reason).endsWith("line 40")};
  reason.scrollTop = reason.scrollHeight;
  return {...found, scrolls: reason.scrollTop > 0, wide: document.documentElement.scrollWidth > innerWidth + 1};
});
