() => {
  window.localStorage.setItem("kvb-orchestrator.galaxy-quality", JSON.stringify("low"));
  window.galaxyReads = 0;
  window.galaxyAhead = 0;
  const now = Date.now.bind(Date);
  Date.now = () => now() + window.galaxyAhead;
  const pass = window.fetch.bind(window);
  window.fetch = (input, init) => {
    window.galaxyReads += String(typeof input === "string" ? input : input.url) === "/api/galaxy" ? 1 : 0;
    return pass(input, init);
  };
}
