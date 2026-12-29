  const CARD_REF = /^(review|ask|decision|rule):([0-9a-f]{16})$/;
  const CARD_WORDS = {review: "Commit card", ask: "Ask card", decision: "Decision card", rule: "Rule card"};
  const PAGE_GONE = "The page of this card left the store after its days. Question, answer and signature stay.";

  /**
   * @param {Object} row a row of the audit log.
   * @returns {string[]|null} [kind, id] of the card the row is about: its item, the card its payload names or the ref of
   * its log line; null for any other row.
   */
  function auditCard(row) {
    let payload = {};
    try {
      payload = JSON.parse(row.payload) || {};
    } catch {
      payload = {};
    }
    const ref = payload.ref || {};
    const found = [row.item, payload.card, `${ref.kind}:${ref.id}`].map((words) => CARD_REF.exec(String(words))).find(Boolean);
    return found ? [found[1], found[2]] : null;
  }

  /**
   * @param {string} kind the card's kind, one of CARD_WORDS.
   * @param {string} id its id.
   * Opens the card, answered or not, in the sheet: its question, options, answer and time, and its page behind a
   * button, or one line once the page left the store (477), which is no error.
   */
  async function openCard(kind, id) {
    const found = await getJson(`/api/cards/${kind}/${id}`);
    if (!found.ok || !found.data) {
      toast("Card not opened", [`${found.status} ${found.text}`.trim().slice(0, 200)], false);
      return;
    }
    const card = found.data;
    const page = card.page === "gone" ? h("p", {class: "muted opened-gone"}, icon("bi-file-earmark-x"), PAGE_GONE)
      : card.page ? h("a", {class: "btn ghost small opened-page", href: card.page, target: "_blank", rel: "noopener noreferrer", ...named("Open the page", "Open the page of this card in a new tab")}, icon("bi-box-arrow-up-right"), "Open the page") : null;
    openSheet(`${CARD_WORDS[kind]}, ${card.decided === null ? "not answered" : "answered"}`, h("article", {class: "stack opened-card", "data-card": `${kind}:${id}`},
      h("h3", {class: "opened-question"}, revealed(card.question)),
      card.options.length ? h("ul", {class: "opened-options"}, card.options.map((label) => h("li", {}, revealed(label)))) : null,
      h("dl", {class: "meta"}, [["Answer", h("span", {class: "opened-answer"}, revealed(card.answer))], ["Answered", card.decided === null ? "not yet" : absolute.format(stampOf(card.decided))], ["Asked", card.created === null ? "-" : absolute.format(stampOf(card.created))], ...(card.agent ? [["Agent", revealed(card.agent)]] : [])]
        .map(([label, value]) => h("div", {}, h("dt", {}, label), h("dd", {}, value)))),
      card.pictures.length ? pictureStrip(card, null) : null,
      card.note ? h("pre", {class: "notes"}, revealedLines(card.note)) : null,
      page), false);
  }

  /**
   * @param {Object} row a row of the audit log.
   * @returns {HTMLElement|null} the button that opens the card the row is about, null for a row about none.
   */
  function auditOpens(row) {
    const card = auditCard(row);
    return card ? h("button", {type: "button", class: "btn small ghost audit-open-card", ...named("Open the card", `${CARD_WORDS[card[0]]} this row is about: question, answer and time`), on: {click: () => openCard(...card)}}, icon("bi-card-text"), "Open the card") : null;
  }
