async (args, {all, sleep, text, until}) => {
  const list = await until(() => document.querySelector("#main .audit-list .audit-row"), 10000);
  if (!list) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const seen = {};
  for (const [name, card] of Object.entries(args.cards)) {
    const [search, id] = [document.querySelector('#page-tools input[aria-label="Search the audit log"]'), card.split(":")[1]];
    search.value = id;
    search.dispatchEvent(new Event("input"));
    const row = await until(() => all("#main .audit-row").find((node) => node.textContent.includes(id)), 5000);
    if (!row) {
      return {error: `no audit row of ${card}`};
    }
    const entry = await wholeEntry(row);
    const button = entry && entry.querySelector(".audit-open-card");
    if (!button) {
      return {error: `no button in the entry of ${card}`};
    }
    button.click();
    const sheet = await until(() => document.querySelector(`.opened-card[data-card="${card}"]`), 5000);
    if (!sheet) {
      return {error: `no sheet of ${card}`};
    }
    await sleep(300);
    const link = sheet.querySelector(".opened-page");
    const answer = link ? await fetch(link.getAttribute("href")) : null;
    const box = sheet.getBoundingClientRect();
    seen[name] = {
      title: text(document.querySelector("#sheet .sheet-head h2")),
      question: text(sheet.querySelector(".opened-question")),
      answer: text(sheet.querySelector(".opened-answer")),
      facts: all("dt", sheet).map((node) => [text(node), text(node.nextElementSibling)]),
      options: all(".opened-options li", sheet).map(text),
      gone: all(".opened-gone", sheet).map(text),
      pictures: all(".picture-thumb .picture-frame", sheet).map((node) => node.dataset.text),
      page: answer ? answer.status : null,
      inside: box.left >= 0 && box.right <= innerWidth + 1,
    };
  }
  return {seen, toasts: all(".toast").map(text), wide: document.documentElement.scrollWidth > innerWidth + 1};
};
