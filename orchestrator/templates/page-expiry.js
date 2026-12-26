  const EXPIRY_STORE = "kvb-orchestrator.hide-expired";
  const EXPIRY_HINT = "Expired: on, the asks, decisions and approvals whose time ran out leave Match, Waits on Operator and the Stream; an item without an expiry mark stays";
  const expiryView = {hide: Expiry.valid(stored(EXPIRY_STORE, false))};

  /**
   * @param {*} item a Match card, a request of Waits on Operator or the record a Stream entry shows.
   * @returns {boolean} whether the Everywhere entry Expired lets it through (Expiry.shown()).
   */
  const expiryShown = (item) => Expiry.shown(expiryView.hide, item);

  /**
   * @returns {number} 1 while the entry hides the expired items, else 0: what it adds to the filter badge.
   */
  const expiryActive = () => (expiryView.hide ? 1 : 0);

  /**
   * @returns {number} how many expired items the hub lists now, each once: the requests of Waits on Operator and the
   * Match cards of the last fetch.
   */
  const expiredCount = () => new Set([...staleRequests().filter(Expiry.expired).map(keyOf), ...(matchView.cards || []).filter(Expiry.expired).map((card) => card.id)]).size;

  /**
   * @param {boolean} hide whether the entry hides the expired items; kept in this browser, every page listing them
   * redraws.
   */
  function setExpiry(hide) {
    expiryView.hide = hide;
    keep(EXPIRY_STORE, hide);
    drawMatch(true);
    drawInbox();
    drawStream();
    drawHome();
    Funnel.paint();
  }

  function expiryReset() {
    if (expiryView.hide) {
      setExpiry(false);
    }
  }

  /**
   * @returns {Object} the Everywhere category Expired of the one filter (298 decision 1): its pane holds one switch,
   * on it hides every expired item on Match, Waits on Operator and the Stream; its count is how many it hides now.
   */
  function expiredCat() {
    const hidden = expiryView.hide ? expiredCount() : 0;
    const draw = () => [h("div", {class: "task-sub-box", "data-sub": "expired", role: "group", "aria-label": "Expired", "data-tip": EXPIRY_HINT},
      h("label", {class: "check task-sub-pick"}, h("input", {type: "checkbox", role: "switch", "data-pick": "expired:hide", checked: expiryView.hide, on: {change: (event) => setExpiry(event.target.checked)}}),
        h("span", {class: "task-filter-word"}, Expiry.label(hidden))))];
    return {id: "expired", label: "Expired", glyph: "bi-hourglass-bottom", count: hidden, draw};
  }
