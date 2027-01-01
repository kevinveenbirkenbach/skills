async (_, {frames, busy}) => {
  let drawn = 0;
  let spin = 0;
  const clear = WebGL2RenderingContext.prototype.clear;
  WebGL2RenderingContext.prototype.clear = function counted(mask) {
    drawn += 1;
    for (const from = performance.now(); performance.now() - from < spin;);
    return clear.call(this, mask);
  };
  location.hash = "#harbour/island";
  const screen = () => document.querySelector("#main .harbour-island[data-ready=true]");
  await needWithin(30000, "the island with its first picture", () => screen() && drawn);
  await needWithin(30000, "the full picture", () => screen().dataset.detail === "2");
  const width = () => screen().querySelector("canvas").width;
  const full = width();
  spin = busy;
  await needWithin(30000, "the lowest detail level", () => screen().dataset.detail === "0");
  await rest();
  await e2eWaits.painted(frames, "the pictures that arrive late are drawn");
  const [from, began] = [drawn, performance.now()];
  await e2eWaits.painted(frames, "a still island is counted over so many frames of the display");
  return {drawn: drawn - from, seconds: (performance.now() - began) / 1000, share: width() / full, detail: screen().dataset.detail};
}
