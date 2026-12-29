async (args, {all, card, screenShown, text, until}) => {
  await screenShown(8000);
  if (!(await until(() => all(".match-card.front .picture-frame[data-state=shown]").length === args.count, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const [head, stripe] = [card(), card().querySelector(".pictures")].map((node) => node.getBoundingClientRect());
  return {
    options: all(".match-options .option", card()).length,
    alt: all(".picture-thumb img", card()).map((node) => node.alt),
    named: all(".picture-thumb", card()).map((node) => text(node.querySelector(".picture-of"))),
    spoken: all(".picture-thumb", card()).map((node) => node.getAttribute("aria-label")),
    inside: stripe.left >= head.left && stripe.right <= head.right,
    foreign: performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => ![location.origin, `blob:${location.origin}`].some((own) => name.startsWith(own)) && !name.startsWith("data:")),
  };
};
