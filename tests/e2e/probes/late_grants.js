async ({all, text}) => {
  const bound = () => all("#popup .caller-bound [data-caller]").map((row) => row.dataset.caller);
  (await need("the operator's picture", () => document.getElementById("operator-avatar"))).click();
  const sheet = await need("the sheet of the agent sessions", () => document.querySelector("#popup .caller-sheet"));
  sheet.open = true;
  await need("the bound sessions", () => bound().length > 1);
  await rest();
  const held = window.e2eHold("/api/principals");
  sheet.open = false;
  await need("the sheet shut", () => !sheet.open);
  await e2eWaits.painted(2);
  sheet.open = true;
  await held.taken;
  const [gone, ...others] = bound();
  document.querySelector(`#popup .caller-bound [data-caller="${gone}"] button`).click();
  await need("the list without the session unbound", () => bound().length === others.length);
  held.free();
  await rest();
  return {gone, others, bound: bound(), said: all("#toasts .toast").map(text)};
}
