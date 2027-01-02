const card = () => document.querySelector("#main .match-card.front");
const pick = async (id) => {
  const tab = await until(() => document.querySelector(`#main .match-deck-dot[data-card="${id}"]`) || (card() && card().dataset.card === id), 8000);
  if (tab instanceof Element) {
    tab.click();
  }
  return until(() => card() && card().dataset.card === id && card(), 8000);
};
