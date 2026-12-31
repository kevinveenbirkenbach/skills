() => {
  const send = window.fetch.bind(window);
  const holds = [];
  /**
   * @param {string} path the address whose next answer waits.
   * @returns {Object} {taken, free}: a promise settled once that answer lies here, and what hands it to the page.
   */
  window.e2eHold = (path) => {
    const hold = {path};
    hold.taken = new Promise((resolve) => {
      hold.take = resolve;
    });
    hold.open = new Promise((resolve) => {
      hold.free = resolve;
    });
    holds.push(hold);
    return hold;
  };
  window.fetch = async (...call) => {
    const [path] = String(call[0] && call[0].url ? call[0].url : call[0]).split("?");
    const at = holds.findIndex((hold) => hold.path === path);
    if (at < 0) {
      return send(...call);
    }
    const [hold] = holds.splice(at, 1);
    const answer = await send(...call);
    hold.take(true);
    await hold.open;
    return answer;
  };
  const first = new URLSearchParams(window.location.search).get("hold");
  if (first) {
    window.e2eHeld = window.e2eHold(first);
  }
}
