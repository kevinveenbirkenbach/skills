  const BIND_REJECT_HINT = "Reject: unbinds only this session key, no passkey needed; its agent asks again with a new key (swipe left)";
  const bindView = {busy: false};

  /**
   * @param {Array<object>} bindings the bindings /api/match listed: agent and fingerprint of each session that waits for
   * the operator's passkey (385 decision 6).
   * @returns {Array<object>} one Match card of kind bind per session, its id and hash its fingerprint, so a session that
   * asks again with a new key is a new card no hidden or dropped store holds; signs is the snapshot of every session one
   * Accept signs, waiting its length. drawMatch() deals them ahead of every other card.
   */
  function bindCards(bindings) {
    const signs = bindings.map((row) => ({agent: row.agent, fingerprint: row.fingerprint}));
    return bindings.map((row) => ({id: `bind:${row.fingerprint.replaceAll(" ", "")}`, kind: "bind", agent: row.agent, fingerprint: row.fingerprint, hash: row.fingerprint,
      title: `Bind this session as ${row.agent}`, signs, waiting: signs.length, blocked: "", stale: false}));
  }

  /**
   * @param {Array<object>} rows sessions as agent and fingerprint.
   * @returns {string} one sorted key over the fingerprints, to tell whether the waiting sessions changed.
   */
  const bindSet = (rows) => rows.map((row) => row.fingerprint).sort().join("|");

  /**
   * @param {object} card a Bind card.
   * @returns {string} what its Accept does: sign every waiting session with one passkey.
   */
  const bindAcceptHint = (card) => (card.waiting === 1 ? "Accept: signs this session with your passkey (swipe right)" : `Accept: signs all ${card.waiting} waiting sessions with one passkey (swipe right)`);

  /**
   * @param {object} card a Bind card.
   * @returns {HTMLElement} its payload: that it binds this session, the session key's fingerprint large enough to
   * compare, what Accept signs with every other session's agent and fingerprint listed, and what Reject does.
   */
  function bindPayload(card) {
    const signs = card.waiting === 1 ? "Accept signs this session with your passkey." : `Accept signs all ${card.waiting} waiting sessions with one passkey; compare each key:`;
    const others = card.signs.filter((row) => row.fingerprint !== card.fingerprint);
    return h("section", {class: "match-payload match-bind"},
      h("p", {class: "match-bind-what"}, `Binds this session to ${card.agent}; its calls wait until you sign. Compare the key with what the agent shows:`),
      h("code", {class: "match-bind-key", "aria-label": "Session key fingerprint"}, card.fingerprint),
      h("p", {class: "match-bind-signs", "data-waiting": String(card.waiting)}, signs),
      others.length ? h("ul", {class: "match-bind-others"}, ...others.map((row) => h("li", {}, h("strong", {}, row.agent), " ", h("code", {}, row.fingerprint)))) : null,
      h("p", {class: "muted"}, "Reject unbinds only this key; its agent asks again with a new key."));
  }

  /**
   * @param {object} card a Bind card.
   * @param {string} verdict accept or reject.
   * @returns {boolean} true once the verdict runs: accept signs the sessions the card shows (signBinds()), reject
   * unbinds its key alone (unbindOne()); neither goes to the release card.
   */
  function boundHere(card, verdict) {
    (verdict === "accept" ? signBinds : unbindOne)(card);
    return true;
  }

  /**
   * @param {object} card the Bind card accepted.
   * @returns {Promise<void>} settled once one passkey assertion over the caller items of exactly the sessions the card
   * listed bound them, as the Agent sessions sheet does, or the operator declined; a waiting list that changed since the
   * card was drawn signs nothing and redraws the deck, and a second Accept meanwhile does nothing.
   */
  async function signBinds(card) {
    if (bindView.busy) {
      return;
    }
    if (bindSet(card.signs) !== bindSet(matchFeed.served.bindings)) {
      toast("Waiting sessions changed", ["Nothing was signed; compare the keys on the new card."], false);
      bindsLeft([]);
      fetchMatch();
      return;
    }
    bindView.busy = true;
    const rows = card.signs;
    let signed = false;
    try {
      signed = await principalSigned("/api/callers/bind/sign", "/api/callers/bind", {bindings: rows}, {bindings: rows}, `Bind ${rows.map((row) => `${row.agent} (${row.fingerprint})`).join(", ")}`, rows.map((row) => ({kind: "caller", ...row})));
    } finally {
      bindView.busy = false;
    }
    bindsLeft(signed ? rows.map((row) => row.fingerprint) : []);
  }

  /**
   * @param {object} card a Bind card.
   * @returns {Promise<void>} settled once /api/callers/unbind answered for its key, which needs no passkey since it only
   * takes rights away; the other sessions keep waiting.
   */
  async function unbindOne(card) {
    const result = await sendJson("/api/callers/unbind", {fingerprint: card.fingerprint});
    toast(result.ok ? `${card.agent} unbound` : "Unbind failed", result.ok ? ["Its agent asks again with a new key."] : fail(result), result.ok);
    bindsLeft(result.ok ? [card.fingerprint] : []);
  }

  /**
   * @param {string[]} gone the fingerprints the hub bound or unbound: their Bind cards leave the deck at once, a read
   * still under way is read again (matchView.epoch) and the deck is read anew; none only redraws the deck.
   */
  function bindsLeft(gone) {
    if (gone.length) {
      matchView.epoch += 1;
      matchView.cards = matchView.cards.filter((card) => card.kind !== "bind" || !gone.includes(card.fingerprint));
      fetchMatch();
    }
    drawMatch(true);
  }
