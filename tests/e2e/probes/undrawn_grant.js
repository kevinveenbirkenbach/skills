async ({all, text, until}, {ask}) => {
  const row = () => document.querySelector(`#main [data-ref="ask:${ask}"]`);
  const grant = () => row() && all("button", row()).find((button) => (button.getAttribute("aria-label") || text(button)).startsWith("Grant"));
  if (!(await until(grant, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  grant().click();
  const toast = await until(() => all(".toast").map(text).find((words) => words.includes("not signed")), 8000);
  return {toast};
}
