  const CONTAINERS_ROUTE = "/api/containers";
  const CONTAINERS_REFRESH = 15000;
  const containerView = {data: null, at: 0, busy: false, box: null};

  async function fetchContainers() {
    if (containerView.busy) {
      return;
    }
    containerView.busy = true;
    containerView.at = Date.now();
    try {
      const response = await fetch(CONTAINERS_ROUTE, {cache: "no-store"});
      if (response.ok) {
        containerView.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    containerView.busy = false;
    drawContainers();
  }

  /**
   * @param {Object} entry a container the rootless runner reported: id, name, image, state, status, job and logs.
   * @returns {HTMLElement} its read-only line; a Docker job's container folds its last log lines below it. No control
   * starts, stops or enters a container (282).
   */
  function containerItem(entry) {
    const head = h("span", {class: "runner-container-head"}, h("strong", {}, entry.name || entry.id), pill(entry.state || "unknown", entry.state === "running" ? "ok" : "info"),
      h("span", {class: "muted"}, entry.status), h("code", {}, entry.image), entry.job ? h("span", {class: "muted", "data-job": entry.job}, `job ${entry.job}`) : null);
    const attrs = {class: "runner-container", "data-container": entry.id};
    if (!entry.logs.length) {
      return h("li", attrs, head);
    }
    return h("li", attrs, h("details", {class: "runner-container-logs"}, h("summary", {}, head), h("pre", {class: "runner-container-log"}, entry.logs.join("\n"))));
  }

  function drawContainers() {
    const box = containerView.box;
    if (!box || !box.isConnected) {
      return;
    }
    const data = containerView.data;
    const listed = data ? data.containers : [];
    const empty = data && data.at ? "The rootless runner reports no container." : "The rootless runner has reported no container yet.";
    box.replaceChildren(h("h4", {}, "Runner containers", h("span", {class: "muted"}, " · read-only")),
      listed.length ? h("ul", {class: "runner-container-list"}, listed.map(containerItem)) : h("p", {class: "muted"}, empty));
  }

  /**
   * @returns {HTMLElement} the Runner containers box of the Queue's Now view (282): the rootless daemon's containers
   * and each Docker job's container logs as the runner last reported them, read-only, refreshed at most every
   * CONTAINERS_REFRESH ms.
   */
  function runnerContainers() {
    containerView.box = h("section", {class: "stack runner-containers", "aria-label": "Runner containers"});
    window.setTimeout(drawContainers, 0);
    if (Date.now() - containerView.at >= CONTAINERS_REFRESH) {
      fetchContainers();
    }
    return containerView.box;
  }
