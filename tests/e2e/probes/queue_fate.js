async ({cancel, reason}, {all, screenShown, text, until}) => {
  const card = (id) => document.querySelector(`${QUEUE_PAGE} .queue-cards [data-job="${id}"]`);
  await screenShown(8000);
  await queuePage();
  await until(() => card(cancel) && card("q-1"), 8000);
  const lines = Object.fromEntries(all(`${QUEUE_PAGE} .queue-card`).map((node) => [node.dataset.job, node.querySelector(".queue-fate") ? text(node.querySelector(".queue-fate")) : null]));
  const sheet = async (id) => {
    card(id).click();
    await until(() => document.querySelector("#sheet .queue-sheet-facts"), 8000);
    return {cancel: Boolean(document.querySelector("#sheet .queue-cancel")), says: text(document.querySelector('#sheet [data-term="Without its session"]'))};
  };
  const running = await sheet("q-1");
  document.querySelector('#sheet [aria-label="Close"]').click();
  await until(() => !document.querySelector("#sheet .queue-sheet-facts"), 8000);
  const alone = await sheet(cancel);
  const fold = document.querySelector("#sheet .queue-cancel");
  fold.querySelector("summary").click();
  const go = fold.querySelector("[data-cancel]");
  const field = fold.querySelector("input");
  const idle = go.disabled;
  field.value = reason;
  field.dispatchEvent(new Event("input", {bubbles: true}));
  const said = text(fold);
  go.click();
  const gone = await until(() => !card(cancel), 45000);
  return {lines, running, alone, idle, said, gone: Boolean(gone), wide: document.documentElement.scrollWidth > innerWidth + 1};
}
