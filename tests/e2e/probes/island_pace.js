async (_, {cpu, frames}) => {
  const pass = window.fetch.bind(window);
  window.fetch = async (...call) => {
    const answer = await pass(...call);
    if (String(call[0]).split("?")[0] !== "/api/harbour") {
      return answer;
    }
    return new Response(JSON.stringify({...await answer.json(), cpu}), {status: 200, headers: {"Content-Type": "application/json"}});
  };
  let drawn = 0;
  const clear = WebGL2RenderingContext.prototype.clear;
  WebGL2RenderingContext.prototype.clear = function counted(mask) {
    drawn += 1;
    return clear.call(this, mask);
  };
  HarbourPace.took = () => HarbourPace.TOP;
  location.hash = "#harbour/island";
  await needWithin(30000, "the island with its first picture", () => document.querySelector("#main .harbour-island[data-ready=true]") && drawn);
  await rest();
  await e2eWaits.painted(frames, "the pictures that arrive late are drawn");
  const [from, began] = [drawn, performance.now()];
  await e2eWaits.painted(frames, "the island is counted over so many frames of the display");
  return {drawn: drawn - from, seconds: (performance.now() - began) / 1000};
}
