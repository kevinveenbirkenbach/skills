  function startTimers() {
    const moving = () => relayout(MOVE);
    const liveSky = () => live() && drawSky();
    const whileShown = (task) => () => document.hidden || task();
    document.addEventListener("visibilitychange", () => document.hidden || [moving, syncRadio, fetchMatch].forEach((task) => task()));
    window.setInterval(poll, 10000);
    window.setInterval(follow, 3000);
    whileShown(fetchMatch)();
    whileShown(watchClosed)();
    window.setInterval(whileShown(watchClosed), CLOSED_POLL);
    window.setInterval(whileShown(moving), RELAYOUT);
    window.setInterval(whileShown(syncTick), 1000);
    window.setInterval(whileShown(liveSky), 30000);
    window.setInterval(syncRadio, 20000);
    window.setInterval(whileShown(() => tree.dom && fetchTree()), 60000);
    window.setInterval(whileShown(waveHands), Waits.WAVE_MS);
  }
