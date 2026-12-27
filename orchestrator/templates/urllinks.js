const UrlLinks = (() => {
  "use strict";
  const RUN = /https?:\/\/[^\s<>"'`|\\^{}⟨⟩«»“”„]+/giu;
  const ENDS = ".,;:!?*";
  const PAIRS = ["()", "[]"];
  const HIDDEN = /[…\p{Cc}\p{Cf}\p{Default_Ignorable_Code_Point}]/u;

  const count = (text, char) => text.split(char).length - 1;

  /**
   * @param {string} run a web address with whatever follows it up to the next space or quote.
   * @returns {string} run without the punctuation of the sentence around it; a closing bracket stays while run holds its opening one.
   */
  function trimmed(run) {
    const spare = new Map(PAIRS.map(([opener, closer]) => [closer, count(run, closer) - count(run, opener)]));
    let end = run.length;
    while (ENDS.includes(run.charAt(end - 1)) || spare.get(run.charAt(end - 1)) > 0) {
      end -= 1;
      spare.set(run.charAt(end), spare.get(run.charAt(end)) - 1);
    }
    return run.slice(0, end);
  }

  /**
   * @param {string} shown a web address as the text shows it.
   * @returns {string} the address it opens; "" for a malformed one, a shortened one, one with an unseen character in it and one that would open another host than it shows: a user name before the host, letters that only look like Latin ones, a number for an address.
   */
  function hrefOf(shown) {
    const host = shown.split(/[/?#]/u)[2].replace(/:\d*$/u, "").toLowerCase();
    const url = URL.canParse(shown) && !HIDDEN.test(shown) ? new URL(shown) : null;
    return url && url.hostname === host ? url.href : "";
  }

  /**
   * @param {string} text what a view shows.
   * @returns {Array<string|Object>} text in order, each web address as {shown, href}.
   */
  function parts(text) {
    const out = [];
    let at = 0;
    for (const found of text.matchAll(RUN)) {
      const shown = trimmed(found[0]);
      const href = hrefOf(shown);
      if (href) {
        out.push(text.slice(at, found.index), {shown, href});
        at = found.index + shown.length;
      }
    }
    return [...out, text.slice(at)].filter((part) => part !== "");
  }

  function linkOf(document, part) {
    const link = document.createElement("a");
    link.setAttribute("class", "url-link");
    link.setAttribute("href", part.href);
    link.setAttribute("target", "_blank");
    link.setAttribute("rel", "noopener noreferrer");
    link.setAttribute("data-tip", "Opens in a new tab");
    link.append(part.shown);
    link.addEventListener("click", (event) => event.stopPropagation());
    return link;
  }

  /**
   * @param {Document} document the page.
   * @param {string} text what an element shows.
   * @returns {Array<Node|string>} what the element appends: text itself, or, once it holds a web address, one inline element with every address as a link to a new tab. A click on a link reaches no card, row or option around it.
   */
  function nodes(document, text) {
    const found = parts(text);
    if (found.every((part) => typeof part === "string")) {
      return [text];
    }
    const box = document.createElement("bdi");
    found.forEach((part) => box.append(typeof part === "string" ? part : linkOf(document, part)));
    return [box];
  }

  return {parts, nodes};
})();
if (typeof module === "object" && module.exports) {
  module.exports = UrlLinks;
}
