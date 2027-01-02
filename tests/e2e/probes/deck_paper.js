/** @returns {object} what the first slide says of its origin in the language of the page, and how many slides stand on paper */
() => {
  const shown = (node) => node.getClientRects().length > 0;
  const slides = [...document.querySelectorAll(".slide")].filter(shown);
  return {
    slides: slides.length,
    origin: [...slides[0].querySelectorAll(".generated")].filter(shown).map((node) => node.textContent),
  };
}
