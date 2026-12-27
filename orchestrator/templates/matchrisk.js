const MatchRisk = (() => {
  "use strict";
  const HOLD_MS = 1000;
  const LABELS = {bind: ["🔐", "Signing"], sudo: ["⚠", "sudo: runs as root"]};
  const WORD = /\bsudo\b/;
  const SPLIT = /\b(sudo)\b/;
  const MARKED = "match-sudo-word";
  const SHOWN = ".match-command-box, .match-file";
  const armed = new Set();
  const press = {timer: 0, host: null};

  /**
   * @param {object} card a Match card.
   * @returns {string} "sudo" for a card the hub flagged sudo (392 decision 3), else "bind" for a bind card, else "";
   * red wins over gold (decision 4).
   */
  const riskOf = (card) => (card && card.root === true ? "sudo" : card && card.kind === "bind" ? "bind" : "");

  /**
   * @param {string} risk a riskOf() result.
   * @returns {string} the head label of that risk, "" for none.
   */
  const labelOf = (risk) => (Object.hasOwn(LABELS, risk) ? `${LABELS[risk][0]} ${LABELS[risk][1]}` : "");

  /**
   * @param {Element} root an element holding shown command or script text.
   * Wraps every word sudo of its text nodes in a mark; a word such as pseudo stays plain. It builds text nodes and
   * elements only, so no shown text is ever parsed as markup.
   */
  function markWords(root) {
    const walker = root.ownerDocument.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const hits = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (WORD.test(node.nodeValue) && !(node.parentElement && node.parentElement.closest(`.${MARKED}`))) {
        hits.push(node);
      }
    }
    hits.forEach((node) => {
      const parts = node.nodeValue.split(SPLIT).map((text, at) => {
        if (at % 2 === 0) {
          return root.ownerDocument.createTextNode(text);
        }
        const mark = root.ownerDocument.createElement("mark");
        mark.className = MARKED;
        mark.textContent = text;
        return mark;
      });
      node.replaceWith(...parts);
    });
  }

  /**
   * @param {HTMLElement} article a sudo card's front article.
   * Marks the sudo words of its command box and its files now and after each later change of them: a file's text
   * is drawn when it opens.
   */
  function watchWords(article) {
    const mark = () => article.querySelectorAll(SHOWN).forEach(markWords);
    mark();
    const seen = new MutationObserver(() => {
      seen.disconnect();
      mark();
      seen.observe(article, {childList: true, subtree: true});
    });
    seen.observe(article, {childList: true, subtree: true});
  }

  /**
   * @param {string} id a card id.
   * @returns {boolean} whether a completed hold armed that card, which it then spends: one hold runs one accept.
   */
  function consume(id) {
    return armed.delete(id);
  }

  function arm(id) {
    armed.add(id);
  }

  function release() {
    window.clearTimeout(press.timer);
    if (press.host) {
      press.host.removeAttribute("data-holding");
    }
    Object.assign(press, {timer: 0, host: null});
  }

  /**
   * @param {HTMLElement} host the card's Accept button, which shows the fill ring.
   * @param {Function} run takes the completed hold: HOLD_MS after the press it runs once.
   * @returns {boolean} whether a hold started; a second press while one runs starts none.
   */
  function begin(host, run) {
    if (press.timer) {
      return false;
    }
    host.setAttribute("data-holding", "true");
    Object.assign(press, {host, timer: window.setTimeout(() => {
      release();
      run();
    }, HOLD_MS)});
    return true;
  }

  /**
   * @param {HTMLElement} button a sudo card's Accept button.
   * @param {Function} run runs the accept once a hold completes.
   * Turns the button into a hold button: a press (pointer, Enter or Space) of HOLD_MS runs it, a shorter one only
   * resets the ring; a plain click runs nothing by itself.
   */
  function holdable(button, run) {
    button.setAttribute("data-risk", "sudo");
    button.style.setProperty("--hold-ms", `${HOLD_MS}ms`);
    const keyed = (event) => event.key === "Enter" || event.key === " ";
    button.addEventListener("pointerdown", (event) => event.button === 0 && begin(button, run));
    ["pointerup", "pointercancel", "pointerleave"].forEach((name) => button.addEventListener(name, release));
    button.addEventListener("keydown", (event) => keyed(event) && !event.repeat && begin(button, run));
    button.addEventListener("keyup", (event) => keyed(event) && release());
    button.addEventListener("blur", release);
  }

  if (typeof window === "object") {
    window.addEventListener("keyup", release, true);
    window.addEventListener("blur", release);
  }

  return {HOLD_MS, riskOf, labelOf, markWords, watchWords, consume, arm, begin, release, holdable};
})();
if (typeof module === "object" && module.exports) {
  module.exports = MatchRisk;
}
