  const GALAXY_LAMP_TONES = {green: "ok", red: "bad", amber: "warn", dark: "neutral"};

  /**
   * @param {Object} body the station flown close to.
   * Opens its deck over the world (406 decision 6): the health lamp, the hardware plaque, one bay per application with
   * its last probe, and the log desk, whose jobs open through the queue's signed log opening (112) as the queue's task
   * sheet opens them; a station the feed no longer holds opens nothing.
   */
  function galaxyDockOpen(body) {
    const view = galaxyView;
    const stations = galaxyOn() && view.feed && Array.isArray(view.feed.stations) ? view.feed.stations : [];
    const station = stations.find((one) => one.id === body.id) || null;
    if (!station) {
      return;
    }
    galaxyDockClose();
    const deck = HarbourGalaxyStations.deck(station);
    const list = h("div", {class: "chips joblog-jobs", role: "group", "aria-label": "Log desk"});
    const host = h("div", {class: "joblog-host"});
    list.append(...(deck.desk.length ? deck.desk.map((job) => jobLogChip(job, list, host)) : [h("p", {class: "muted"}, "No deploy to this station in the queue history.")]));
    const bays = deck.bays.map((one) => h("li", {class: "galaxy-dock-bay", "data-application": one.application, "data-probe": one.state}, h("strong", {}, one.application), " ", h("span", {class: "muted"}, one.words)));
    const box = h("div", {class: "galaxy-order galaxy-dock", role: "dialog", "aria-label": `Deck of ${deck.title}`, "data-station": deck.id},
      h("div", {class: "galaxy-order-head"}, h("strong", {}, `Deck · ${deck.title}`), iconBtn("bi-x-lg", "Close", "btn small ghost", galaxyDockClose, "Close (Escape)")),
      h("p", {class: "galaxy-dock-lamp", "data-lamp": deck.lamp.state}, pill(deck.lamp.words, GALAXY_LAMP_TONES[deck.lamp.state])),
      h("div", {class: "galaxy-dock-plaque", role: "group", "aria-label": "Hardware"}, ...deck.plaque.map((line) => h("div", {class: "galaxy-dock-line"}, line))),
      h("ul", {class: "galaxy-dock-bays", "aria-label": "Bays"}, ...(bays.length ? bays : [h("li", {class: "muted"}, "No application assigned to this host.")])),
      h("section", {class: "galaxy-dock-desk", "aria-label": "Log desk"}, h("h3", {}, "Log desk"), list, host));
    box.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        galaxyDockClose();
      }
    });
    view.dock = box;
    view.dom.stage.dataset.dock = deck.id;
    view.dom.stage.append(box);
  }

  function galaxyDockClose() {
    const view = galaxyView;
    if (!view.dock) {
      return;
    }
    endJobLog();
    vanish(view.dock);
    view.dock = null;
    if (view.dom) {
      delete view.dom.stage.dataset.dock;
      view.dom.stage.focus({preventScroll: true});
    }
  }
