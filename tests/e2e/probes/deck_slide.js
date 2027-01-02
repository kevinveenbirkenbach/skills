/**
 * @returns {object} what a reader of a deck sees: the open slide, its language and words, what stands out of the window,
 * what lies under the bar at the foot, how many cells are too narrow for their words, in how many rows the marks do not
 * stand side by side, the answer to the quiz, and every address the page asked for
 */
() => {
  const slide = document.querySelector(".slide.on");
  const shown = (node) => node.getClientRects().length > 0;
  const words = (selector) => [...slide.querySelectorAll(selector)].filter(shown).map((node) => node.textContent.trim().replace(/\s+/g, " "));
  const bar = document.querySelector("footer.bar").getBoundingClientRect();
  const wide = window.innerWidth >= 900;
  return {
    id: slide.id,
    language: document.documentElement.lang,
    title: document.title,
    heading: words("h1, h2"),
    why: words(".why"),
    status: slide.querySelector(".why") && slide.querySelector(".why").getAttribute("role"),
    count: document.querySelector(".count b").textContent,
    sideways: document.documentElement.scrollWidth > window.innerWidth,
    outside: [...slide.querySelectorAll("*")].filter((node) => shown(node) && !node.closest(".scroll, pre, .unseen") && node.getBoundingClientRect().right > window.innerWidth + 1).length,
    covered: wide && slide.querySelector(".stage").getBoundingClientRect().bottom > bar.top + 1,
    narrow: [...slide.querySelectorAll("th, td, .unknown")].filter((node) => node.scrollWidth > node.clientWidth + 1 || (node.className === "unknown" && node.getClientRects().length > 1)).length,
    apart: [...slide.querySelectorAll("tr")].filter((row) => new Set([...row.children].slice(2).map((cell) => cell.getBoundingClientRect().top)).size > 1).length,
    focus: document.activeElement.getAttribute("data-answer") || document.activeElement.className,
    asked: performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => !name.startsWith("data:")),
  };
}
