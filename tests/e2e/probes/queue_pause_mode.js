(async (args, {queuePage, rest, screenShown, until}) => {
  const tab = () => document.querySelector("#main .queue-tab");
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
    }
    return send(path, init);
  };
  await screenShown(8000);
  await queuePage();
  await rest();
  (await until(() => tab() && tab().querySelector("[data-pause-menu]"), 8000)).click();
  (await until(() => tab().querySelector(`[data-pause-who="${args.who}"]`), 4000)).click();
  (await until(() => tab().querySelector(`[data-pause-switch="${args.turned}"]`), 4000)).click();
  (await until(() => tab().querySelector("[data-pause-apply]"), 4000)).click();
  await until(() => signs.length, 8000);
  await rest();
  return {signs};
})
