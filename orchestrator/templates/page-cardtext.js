  const NAMES_A_SITE = /:\/\/|[\p{L}\p{N}-][.。]\p{L}{2,}|localhost|\d+(?:\.\d+){3}/iu;

  /**
   * @param {Object} part a {tag: "a"} part of CardText.words().
   * @returns {HTMLElement|string} its words as a link to a new tab with the host it opens beside them; the text as its agent wrote it when UrlLinks refuses the address or when the words themselves read like a site, so no link says another site than it opens. The rest of the address stands in the hint.
   */
  function namedLink(part) {
    const [found, ...others] = UrlLinks.parts(part.address);
    if (others.length || !found.href || NAMES_A_SITE.test(part.shown.normalize("NFKC"))) {
      return revealedLines(part.whole);
    }
    const link = h("a", {class: "url-link", href: found.href, target: "_blank", rel: "noopener noreferrer", "data-tip": found.href, on: {click: (event) => event.stopPropagation()}}, revealed(part.shown));
    return h("span", {class: "card-link"}, link, ` (${new URL(found.href).host})`);
  }

  /**
   * @param {string} text a paragraph, a list item or the words of an option.
   * @returns {Array<HTMLElement|string>} CardText.words() drawn: a file opens in VS Code by a click that reaches no card, row or option around it; h() turns the web addresses into links.
   */
  const cardWords = (text) => CardText.words(text).map((part) => {
    if (typeof part === "string") {
      return revealedLines(part);
    }
    if (part.tag === "a") {
      return namedLink(part);
    }
    const run = h(part.tag, {class: part.path ? "path" : null}, revealed(part.shown));
    return part.path ? h("span", {class: "card-path", on: {click: (event) => event.stopPropagation()}}, pathLink(part.path, {class: "path-link", title: `${revealed(part.path)}: ${PATH_ACTIONS}`}, run)) : run;
  });

  function cardBlock(block) {
    if (block.kind === "list") {
      return h(block.ordered ? "ol" : "ul", {}, block.items.map((item) => h("li", {value: item.number}, cardWords(item.text))));
    }
    return h(block.kind === "head" ? "h3" : "p", {}, cardWords(block.text));
  }

  /**
   * @param {string} text the question of a decision card.
   * @param {string} tag the element of its first paragraph.
   * @param {string} cls the class of that element.
   * @returns {HTMLElement[]} the first paragraph, which leads, and, when there is more, one .card-text with the headings, paragraphs and lists behind it.
   */
  function questionParts(text, tag, cls) {
    const blocks = CardText.blocks(text);
    const rest = blocks.length && blocks[0].kind !== "list" ? blocks.slice(1) : blocks;
    return [rest === blocks ? null : h(tag, {class: cls}, cardWords(blocks[0].text)), rest.length ? h("div", {class: "card-text"}, rest.map(cardBlock)) : null].filter(Boolean);
  }
