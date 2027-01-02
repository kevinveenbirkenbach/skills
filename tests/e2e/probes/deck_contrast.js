/**
 * @returns {object} the ground of the page as its brightness from 0 to 1, and of every text in sight on the open slide and in
 * the bar at the foot the one that stands out least: its words and its contrast by WCAG 2.2
 */
() => {
  const parts = (colour) => { const [red, green, blue, alpha] = colour.match(/[\d.]+/g).map(Number); return [red, green, blue, alpha === undefined ? 1 : alpha]; };
  const over = (top, ground) => top.slice(0, 3).map((value, at) => value * top[3] + ground[at] * (1 - top[3]));
  const ground = (node) => {
    const own = parts(getComputedStyle(node).backgroundColor);
    return own[3] === 1 || !node.parentElement ? own.slice(0, 3) : over(own, ground(node.parentElement));
  };
  const bright = (colour) => {
    const [red, green, blue] = colour.map((value) => value / 255).map((value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4));
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
  };
  const contrast = (node) => {
    const behind = ground(node);
    const [dark, light] = [bright(behind), bright(over(parts(getComputedStyle(node).color), behind))].sort((one, other) => one - other);
    return (light + 0.05) / (dark + 0.05);
  };
  const told = (node) => [...node.childNodes].some((child) => child.nodeType === Node.TEXT_NODE && child.textContent.trim());
  const texts = [...document.querySelectorAll(".slide.on *, footer.bar *")].filter((node) => node.getClientRects().length && told(node) && !node.closest(":disabled, .unseen"));
  const [worst] = texts.map((node) => ({contrast: contrast(node), words: node.textContent.trim().slice(0, 60), id: document.querySelector(".slide.on").id})).sort((one, other) => one.contrast - other.contrast);
  return {ground: bright(ground(document.body)), ...worst};
}
