async ({card, deckKey, sleep, until}) => {
  const page = card().dataset.page;
  deckKey("a");
  const field = await until(() => card().querySelector(".match-comment textarea"), 3000);
  field.value = "split it";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  card().querySelector(".match-comment .match-save").click();
  await until(() => !card().querySelector(".match-comment textarea"), 3000);
  await sleep(300);
  if (card().dataset.page === page) {
    deckKey("a");
  }
};
