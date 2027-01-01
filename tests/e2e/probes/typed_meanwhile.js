async ({all, text}, {open, field, send, path, words, more}) => {
  const OPEN = {
    agent: async () => {
      const links = () => all("#main button.agent-link").filter((node) => node.getClientRects().length);
      (await need("the name of an agent", () => links()[0])).click();
    },
    person: async (id) => {
      (await need("the person among the agents", () => document.querySelector(`#main [data-pick="${id}"]`))).dispatchEvent(new MouseEvent("click", {bubbles: true}));
    },
    source: async (id) => {
      const card = await untilPaged(() => document.querySelector(id), 15000);
      if (card.dataset.open === "false") {
        card.click();
      }
      (await need("Edit on the card", () => all("button", document.querySelector(id)).find((node) => text(node) === "Edit"))).click();
    },
  };
  await OPEN[open.kind](open.id);
  const box = await need("the box for the words", () => document.querySelector(field));
  const type = (value) => {
    box.value = value;
    box.dispatchEvent(new Event("input", {bubbles: true}));
  };
  await rest();
  type(words);
  const held = window.e2eHold(path);
  document.querySelector(send).click();
  await held.taken;
  type(`${words}${more}`);
  held.free();
  await need("the note about the message", () => all("#toasts .toast").length);
  await rest();
  return {left: box.value, said: all("#toasts .toast").map(text)};
}
