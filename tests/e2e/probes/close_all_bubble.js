async ({all, sleep, text, until}, {cue}) => {
  const layer = document.getElementById("bubbles");
  const spoken = () => all('.speech-bubble[data-anchored="true"]:not(.leaving):not([data-vanishing])', layer);
  const notices = () => all("#toasts > .notice:not([data-vanishing])");
  const closeAll = () => document.querySelector("#toasts > .notice-all:not([hidden])");
  if (!(await until(() => document.getElementById("bubbles-toggle").getAttribute("aria-pressed") === "true" && !layer.hidden && document.getElementById("task-bookmark"), 15000))) {
    return {error: "bubbles stay off"};
  }
  await sleep(1500);
  notices().forEach((node) => node.querySelector(".notice-close").click());
  await until(() => !notices().length, 4000);
  await fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: cue, voice: ""}), cache: "no-store"});
  window.dispatchEvent(new Event("focus"));
  if (!(await until(() => spoken()[0], 20000))) {
    return {error: "no speech bubble"};
  }
  const alone = Boolean(closeAll());
  document.getElementById("task-bookmark").click();
  await until(() => notices().length, 4000);
  const shown = Boolean(await until(closeAll, 2000));
  const bubble = spoken()[0];
  if (!shown) {
    return {alone, shown, bubble: Boolean(bubble)};
  }
  closeAll().click();
  const gone = Boolean(await until(() => !bubble.isConnected, 3000));
  await until(() => !notices().length, 3000);
  return {alone, shown, bubble: Boolean(bubble), gone, left: notices().map(text), after: Boolean(closeAll())};
}
