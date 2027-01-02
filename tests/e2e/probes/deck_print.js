/** @returns {string[]} what can be read under each quiz in the language of the page while the deck is at the printer, "" where nothing shows */
() => {
  const seen = (node) => node.getClientRects().length > 0 && getComputedStyle(node).visibility === "visible";
  const mine = [...document.querySelectorAll(".quiz")].filter((quiz) => quiz.closest("[lang]").lang === document.documentElement.lang);
  window.dispatchEvent(new Event("beforeprint"));
  const told = mine.map((quiz) => [...quiz.querySelectorAll(".why")].filter(seen).map((node) => node.textContent.trim()).join(" "));
  window.dispatchEvent(new Event("afterprint"));
  return told;
}
