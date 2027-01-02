async ({all, until, rest, text, rowOf, cursorTo, inboxShown, state}) => {
  if (!(await until(() => all("#main .inbox-list > li").length === 6, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await cursorTo(rowOf("echo cursor").dataset.ref);
  await inboxShown(() => rowOf("echo marked words"), 8000);
  await rest();
  window.dispatchEvent(new Event("focus"));
  return {asked: await until(() => window.__asked(), 4000), ...state()};
};
