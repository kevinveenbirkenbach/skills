  const MACHINE_POLL = 15000;
  const machineView = {data: null, now: null, kept: {}, rebase: false, dom: null, steer: null, timer: 0, saving: false, at: 0, asked: 0};

  /**
   * @param {Object} gauge an entry of MachinePanel.GAUGES.
   * @returns {Object} {gauge, root, value, fill, cap, cores}: one gauge with its icon and one-line name, the tooltip
   * naming the source file and unit, and for the temperature the hold marker and the core median, second and max beside the
   * package (MachinePanel.cores(), requirement 410 decision 7); cap and cores null but for the temperature.
   */
  function machineGauge(gauge) {
    const value = h("span", {class: "mach-value"}, "–");
    const fill = h("span", {class: "mach-fill"});
    const temp = gauge.id === "temp";
    const cap = temp ? h("span", {class: "mach-cap", "aria-hidden": "true", hidden: true}) : null;
    const cores = temp ? h("span", {class: "mach-cores"}) : null;
    const tip = cap ? `${gauge.tip}; ${MachinePanel.CAP_MARK}` : gauge.tip;
    const root = h("div", {class: `mach-gauge mach-${gauge.id}`, "data-gauge": gauge.id, role: "meter", "aria-valuemin": "0", ...named(gauge.name, tip), "data-tip": tip},
      h("span", {class: "mach-name"}, icon(gauge.icon), h("span", {class: "mach-label"}, gauge.name)), value, h("span", {class: "mach-track"}, fill, cap), cores);
    return {gauge, root, value, fill, cap, cores};
  }

  /**
   * @param {Object[]} gauges machineGauge() results.
   * @param {Object} data the /api/machine answer.
   * Fills each gauge from data; aria-valuenow and aria-valuemax carry the reading and its full scale in the sampler's
   * unit, aria-valuetext the text the gauge shows.
   */
  function drawMachineGauges(gauges, data) {
    for (const dom of gauges) {
      const found = MachinePanel.reading(dom.gauge, data);
      const scale = MachinePanel.full(dom.gauge, data);
      dom.value.textContent = found.text;
      for (const [name, value] of [["aria-valuenow", found.value], ["aria-valuemax", scale]]) {
        if (value === null) {
          dom.root.removeAttribute(name);
        } else {
          dom.root.setAttribute(name, String(value));
        }
      }
      dom.root.setAttribute("aria-valuetext", found.text);
      dom.root.classList.toggle("is-hot", found.hot);
      dom.fill.style.width = `${Math.round(found.share * MachinePanel.PERCENT)}%`;
      if (dom.cap) {
        dom.cap.hidden = found.cap === null;
        dom.cap.style.left = `${Math.round((found.cap || 0) * MachinePanel.PERCENT)}%`;
      }
      if (dom.cores) {
        dom.cores.textContent = MachinePanel.cores(data);
      }
    }
  }

  /**
   * @param {Object} limit an entry of MachinePanel.LIMITS.
   * @returns {Object} {limit, root, value, fill}: one gauge of an inotify count against its kernel limit (requirement
   * 418), named and filled like machineGauge().
   */
  function machineLimit(limit) {
    const value = h("span", {class: "mach-value"}, "–");
    const fill = h("span", {class: "mach-fill"});
    const root = h("div", {class: `mach-gauge mach-${limit.id}`, "data-gauge": limit.id, role: "meter", "aria-valuemin": "0", ...named(limit.name, limit.tip), "data-tip": limit.tip},
      h("span", {class: "mach-name"}, icon(limit.icon), h("span", {class: "mach-label"}, limit.name)), value, h("span", {class: "mach-track"}, fill));
    return {limit, root, value, fill};
  }

  /**
   * @param {Object[]} limits machineLimit() results.
   * @param {Object} data the /api/machine answer.
   * Fills each from MachinePanel.limitReading(): the text and aria-valuetext used / max and percent, aria-valuenow and
   * aria-valuemax the count and the limit, dropped without them, and the tooltip naming the top watch holders.
   */
  function drawMachineLimits(limits, data) {
    for (const dom of limits) {
      const found = MachinePanel.limitReading(dom.limit, data);
      dom.value.textContent = found.text;
      for (const [name, value] of [["aria-valuenow", found.used], ["aria-valuemax", found.max]]) {
        if (value === null) {
          dom.root.removeAttribute(name);
        } else {
          dom.root.setAttribute(name, String(value));
        }
      }
      dom.root.setAttribute("aria-valuetext", found.text);
      dom.root.setAttribute("data-tip", found.tip);
      dom.root.setAttribute("data-tip", found.tip);
      dom.fill.style.width = `${Math.round(found.share * MachinePanel.PERCENT)}%`;
    }
  }

  const machineShown = () => [machineView.dom, machineView.steer].some((part) => part !== null && part.panel.isConnected);

  function drawMachine() {
    const data = machineView.data;
    if (!data) {
      return;
    }
    if (machineView.dom) {
      drawMachineGauges(machineView.dom.gauges, data);
      drawMachineLimits(machineView.dom.limits, data);
      machineView.dom.busiest.textContent = MachinePanel.outsiders(data);
    }
    drawMachineControls(data);
  }

  async function fetchMachine() {
    machineView.asked += 1;
    const asked = machineView.asked;
    try {
      const response = await fetch("/api/machine", {cache: "no-store"});
      const data = response.ok ? await response.json() : null;
      if (asked !== machineView.asked) {
        return;
      }
      if (data) {
        machineView.data = machineAdopted(data);
      }
    } catch {
      ui.offline = true;
    }
    machineView.at = Date.now();
    drawMachine();
  }

  function machinePoll() {
    if (!machineView.timer) {
      machineView.timer = window.setInterval(() => machineShown() && !document.hidden && fetchMachine(), MACHINE_POLL);
    }
    window.setTimeout(() => {
      drawMachine();
      fetchMachine();
    }, 0);
  }

  /**
   * @returns {Element} the Resources › Machine leaf (requirements 308, 313, 314): the live gauges alone, temperature,
   * throttle, load, clock and throughput, then the inotify watches and instances against their limits (418), the
   * programs outside the queue with the most processor time, a link to
   * Controls › Queue, where the band, the thermal steps and "Jobs nachrangig" are steered (334 decision 3, 410 decision
   * 7), and one to Controls › Machine for the energy preference and the inotify watch limit; Resources shows, Controls
   * steers.
   */
  function machineScreen() {
    const gauges = MachinePanel.GAUGES.map(machineGauge);
    const limits = MachinePanel.LIMITS.map(machineLimit);
    const toQueue = () => {
      queueTab.sub = QueueTab.sub("settings");
      keep(QueueTab.KEY, queueTab.sub);
    };
    const steer = h("a", {class: "btn small soft icon-only mach-steer", "data-steer": "queue", href: Nav.hashOf("tasks", "queue"), on: {click: toQueue}, ...named("Controls › Queue", "Controls › Queue: the band, the thermal steps and Jobs nachrangig are steered there")}, icon("bi-sliders2"));
    const energy = h("a", {class: "btn small soft icon-only mach-steer", "data-steer": "energy", href: Nav.hashOf("rules", "machine"), ...named("Controls › Machine", "Controls › Machine: the energy preference and the inotify watch limit are steered there")}, icon("bi-lightning-charge"));
    const busiest = h("p", {class: "muted", "data-part": "busiest", "data-tip": "Processor time since the last sample in percent of all cores, of the programs that still run; containers of a queue job count as outside"});
    const panel = h("section", {class: "card mach-panel", "data-panel": "resources/machine", "aria-label": "Machine"}, h("div", {class: "mach-gauges"}, [...gauges, ...limits].map((gauge) => gauge.root)), busiest);
    machineView.dom = {gauges, limits, panel, busiest};
    machinePoll();
    return h("div", {class: "graph resources machine"}, PageBar.tools("resources", boxHead("Machine", "", h("div", {class: "toolbar"}, steer, energy))), panel, SlowRequests.section());
  }

  /**
   * @returns {Element} the Home widget: the gauges of MachinePanel.GAUGES marked home, opening the Machine leaf on
   * click.
   */
  function homeMachine() {
    homeFetch("machine", () => (machineView.data === null || Date.now() - machineView.at > MACHINE_POLL ? fetchMachine() : null));
    const gauges = MachinePanel.GAUGES.filter((gauge) => gauge.home).map(machineGauge);
    if (machineView.data) {
      drawMachineGauges(gauges, machineView.data);
    }
    return h("a", {class: "mach-home", href: "#resources/machine", ...named("Machine", "Machine: open the Resources › Machine leaf")}, gauges.map((gauge) => gauge.root));
  }
