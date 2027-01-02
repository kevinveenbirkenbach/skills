() => {
  window.localStorage.setItem("kvb-orchestrator.galaxy-quality", JSON.stringify("low"));
  window.galaxyDrawn = [];
  const spy = window.setInterval(() => {
    if (typeof HarbourGalaxyPaper !== "object") {
      return;
    }
    window.clearInterval(spy);
    const made = HarbourGalaxyPaper.body;
    HarbourGalaxyPaper.body = (paper, spec) => {
      const group = made(paper, spec);
      window.galaxyDrawn.push([spec.id, group.children.map((child) => child.name).filter(Boolean)]);
      return group;
    };
  }, 5);
}
