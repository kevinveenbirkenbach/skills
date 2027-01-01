async ({ref}, {all, text, until}) => {
  const row = () => document.querySelector(`#main .inbox-list > li[data-ref="${ref}"]`);
  if (!(await until(row, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const button = row().querySelector("[data-on-card]");
  if (!button) {
    return {error: text(row()).slice(0, 300)};
  }
  const label = text(button);
  button.click();
  const said = await until(() => all("#toasts .toast").map((toast) => text(toast.querySelector("strong"))).find((words) => words.includes("already done")), 8000);
  await until(() => !row() && all("#main .inbox-list > li").length, 4000);
  return {label, said: said || null, listed: Boolean(row())};
}
