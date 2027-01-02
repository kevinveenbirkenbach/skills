(async () => {
  PAGE_PARTS;
  await rest();
  const root = card().querySelector('.match-file[data-path="changed.png"] .image-compare');
  const slider = root.querySelector(".image-slider");
  const [before, after] = ["old", "new"].map((side) => getComputedStyle(root.querySelector(`[data-side="${side}"] > .image-plain`)));
  const boxes = ["old", "new"].map((side) => root.querySelector(`[data-side="${side}"] img`).getBoundingClientRect());
  return {view: root.dataset.view, pressed: all(".image-view", root).map((button) => button.getAttribute("aria-pressed")), slider: slider.hidden ? null : [slider.value, slider.getAttribute("aria-valuetext"), slider.getAttribute("aria-label")],
    clip: [before.clipPath, after.clipPath], shade: after.opacity, same: Math.abs(boxes[0].left - boxes[1].left) < 1 && Math.abs(boxes[0].top - boxes[1].top) < 1, card: card().dataset.card, focus: document.activeElement.className};
})()
