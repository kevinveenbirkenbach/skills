async ({all, text}, {node}) => {
  const drawn = () => {
    const note = document.querySelector("#main .space-note");
    return document.querySelector("#main .graph3d canvas") && note && !/^(Loading|$)/.test(text(note));
  };
  await needWithin(15000, "the 3D graph", drawn);
  await rest();
  const field = document.querySelector('#page-tools input[aria-label="Find a node"]');
  field.value = node;
  field.dispatchEvent(new Event("input", {bubbles: true}));
  const chip = await need("the hit of the search", () => all("#page-tools .hits .chip").find((one) => one.dataset.hit === node));
  const cover = document.createElement("div");
  cover.style.cssText = "position: fixed; inset: 0; z-index: 2147483647;";
  document.body.append(cover);
  chip.click();
  const dialog = document.getElementById("popup");
  const line = () => dialog.open && dialog.querySelector(".leader line").getAttribute("display") === "inline";
  await need("the popup of the node", () => dialog.open);
  await dwell(700, "the graph stays covered for that long, as it did when the line stayed away");
  const covered = line();
  const since = performance.now();
  cover.remove();
  await needWithin(9000, "the line to the node", line);
  return {covered, ms: Math.round(performance.now() - since)};
}
