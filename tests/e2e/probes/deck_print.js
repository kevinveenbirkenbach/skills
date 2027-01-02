/** @returns {string[]} what stands under each quiz in the language of the page once the deck goes to the printer */
() => {
  window.dispatchEvent(new Event("beforeprint"));
  return [...document.querySelectorAll(".quiz")].filter((quiz) => quiz.closest("[lang]").lang === document.documentElement.lang).map((quiz) => quiz.querySelector(".why").textContent.trim());
}
