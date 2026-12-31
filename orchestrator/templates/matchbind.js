  const bindView = {busy: false};

  /**
   * @param {Object} card a Match card.
   * @param {function(string): HTMLElement} link draws an agent by its name.
   * @returns {HTMLElement} the agent its head names: of a bind card exactly the name its passkey binds, else agentNow(); "-" for none.
   */
  const cardAgent = (card, link) => {
    if (!card.agent) {
      return link("-");
    }
    return card.kind === "bind" ? link(card.agent) : agentNow(card.agent, link);
  };

  /**
   * @param {object} card a Bind card.
   * @returns {string} what its Reject does: it unbinds only that key, and while a plain binding's agent asks again with a
   * new key, a rebind's session asks again only by its own caller_bind, the name staying with the bound key (409).
   */
  const bindRejectHint = (card) => `Reject: unbinds only this session key, no passkey needed; ${card.replaces ? `${card.agent} stays with the bound key and this session asks again only by its own caller_bind` : "its agent asks again with a new key"} (swipe left)`;

  /**
   * @param {object} row a session that waits for the passkey, as /api/match or /api/principals lists it.
   * @returns {object} what one Accept signs of it: agent and fingerprint, and replaces only for a rebind (409), the
   * fingerprint of the bound key its signature retires, so a plain binding signs what it signed before.
   */
  const bindRow = (row) => ({agent: row.agent, fingerprint: row.fingerprint, ...(row.replaces ? {replaces: row.replaces} : {})});

  /**
   * @param {object} row a session as bindRow() keeps it.
   * @returns {string} its fingerprint and, for a rebind, the key it replaces, so a rebind whose holder left reads as
   * another session than the plain binding it turns into.
   */
  const bindKey = (row) => (row.replaces ? `${row.fingerprint} replaces ${row.replaces}` : row.fingerprint);

  /**
   * @param {string} fingerprint the fingerprint of the bound key a rebind retires.
   * @returns {HTMLElement} "replaces" and that fingerprint, shown beside the new key (409).
   */
  const replacedKey = (fingerprint) => h("span", {class: "match-bind-replaces"}, "replaces ", h("code", {"aria-label": "Fingerprint of the bound key it replaces"}, fingerprint));

  /**
   * @param {object} row a session that waits for the passkey, as /api/match or /api/principals lists it.
   * @returns {boolean} whether one Accept signs it alone: a rebind (409), or a plain ask whose name another plain ask
   * shares (contested), so the operator picks one by its key and ask age and the other bindings never wait on it.
   */
  const signsAlone = (row) => Boolean(row.replaces || row.contested);

  /**
   * @param {number} epoch the second a session asked for its name.
   * @returns {string} how long ago, in whole minutes.
   */
  const askedAgo = (epoch) => `asked ${Math.max(0, Math.round((Date.now() / 1000 - epoch) / 60))} min ago`;

  /**
   * @param {Array<object>} rows the sessions one passkey assertion signs, as bindRow() keeps them.
   * @returns {Promise<boolean>} whether the hub bound them, for the Match deck and the Agent sessions sheet alike: the
   * prompt names each agent, its key's fingerprint and, for a rebind, the key it replaces.
   */
  const signBindings = (rows) => principalSigned("/api/callers/bind/sign", "/api/callers/bind", {bindings: rows}, {bindings: rows},
    `Bind ${rows.map((row) => `${row.agent} (${row.fingerprint}${row.replaces ? `, replaces ${row.replaces}` : ""})`).join(", ")}`, rows.map((row) => ({kind: "caller", ...row})));

  /**
   * @param {Array<object>} bindings the bindings /api/match listed: agent and fingerprint of each session that waits for
   * the operator's passkey (385 decision 6), and replaces for a rebind.
   * @returns {Array<object>} one Match card of kind bind per session, its id its fingerprint and its hash bindKey(), so a
   * session that asks again with a new key is a new card no hidden or dropped store holds and a rebind whose holder left
   * redraws as a plain binding; signs is what its Accept signs, waiting its length: every plain binding together, but
   * each one signsAlone() keeps apart alone, since neither rides along a batch (409). drawMatch() deals them ahead of
   * every other card.
   */
  function bindCards(bindings) {
    const plain = bindings.filter((raw) => !signsAlone(raw)).map(bindRow);
    return bindings.map((raw) => {
      const row = bindRow(raw);
      const signs = signsAlone(raw) ? [row] : plain;
      return {id: `bind:${row.fingerprint.replaceAll(" ", "")}`, kind: "bind", ...row, contested: raw.contested, hash: `${bindKey(row)}${raw.contested ? " contested" : ""}`, title: `Bind this session as ${row.agent}`,
        signs, waiting: signs.length, blocked: "", stale: false};
    });
  }

  /**
   * @param {Array<object>} rows sessions as bindRow() keeps them.
   * @returns {string} one sorted key over their bindKey(), to tell whether the sessions an Accept signs changed.
   */
  const bindSet = (rows) => rows.map(bindKey).sort().join("|");

  /**
   * @param {object} card a Bind card.
   * @returns {string} what its Accept does: sign the sessions it lists with one passkey.
   */
  const bindAcceptHint = (card) => (card.waiting === 1 ? "Accept: signs this session with your passkey (swipe right)" : `Accept: signs these ${card.waiting} waiting sessions with one passkey (swipe right)`);

  /**
   * @param {object} card a Bind card.
   * @returns {HTMLElement} its payload: that it binds this session, the session key's fingerprint large enough to
   * compare and, for a rebind, the fingerprint of the bound key it replaces beside it, what Accept signs with every
   * other session's agent and fingerprints listed, and what Reject does.
   */
  function bindPayload(card) {
    const signs = card.waiting === 1 ? "Accept signs this session with your passkey." : `Accept signs these ${card.waiting} waiting sessions with one passkey; compare each key:`;
    const others = card.signs.filter((row) => row.fingerprint !== card.fingerprint);
    const what = card.replaces ? `Moves ${card.agent} to this session; the bound key it replaces is never taken again. Compare both keys with what the agent shows:`
      : `Binds this session to ${card.agent}; its calls wait until you sign. Compare the key with what the agent shows:`;
    return h("section", {class: "match-payload match-bind"},
      h("p", {class: "match-bind-what"}, what),
      h("code", {class: "match-bind-key", "aria-label": "Session key fingerprint"}, card.fingerprint),
      card.replaces ? replacedKey(card.replaces) : null,
      card.contested ? h("p", {class: "match-bind-contested"}, `Another session asks for ${card.agent} too; this key ${askedAgo(card.contested)}. Accept binds this one alone, Reject the other.`) : null,
      h("p", {class: "match-bind-signs", "data-waiting": String(card.waiting)}, signs),
      others.length ? h("ul", {class: "match-bind-others"}, ...others.map((row) => h("li", {}, h("strong", {}, row.agent), " ", h("code", {}, row.fingerprint)))) : null,
      h("p", {class: "muted"}, card.replaces ? `Reject unbinds only this key; ${card.agent} stays with the bound key and this session asks again only by its own caller_bind.`
        : "Reject unbinds only this key; its agent asks again with a new key."));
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
   * listed bound them (signBindings()), or the operator declined; sessions that changed since the card was drawn, as
   * the card drawn now from the served bindings would sign them, sign nothing and redraw the deck, and a second Accept
   * meanwhile does nothing.
   */
  async function signBinds(card) {
    if (bindView.busy) {
      return;
    }
    const drawn = bindCards(matchFeed.served.bindings).find((one) => one.id === card.id);
    if (!drawn || bindSet(drawn.signs) !== bindSet(card.signs)) {
      toast("Waiting sessions changed", ["Nothing was signed; compare the keys on the new card."], false);
      bindsLeft([]);
      fetchMatch();
      return;
    }
    bindView.busy = true;
    const rows = card.signs;
    let signed = false;
    try {
      signed = await signBindings(rows);
    } finally {
      bindView.busy = false;
    }
    bindsLeft(signed ? rows.map((row) => row.fingerprint) : []);
  }

  /**
   * @param {object} card a Bind card.
   * @returns {Promise<void>} settled once /api/callers/unbind answered for its key, which needs no passkey since it only
   * takes rights away; the other sessions keep waiting, and a rebind's session asks again only by its own caller_bind.
   */
  async function unbindOne(card) {
    const result = await sendJson("/api/callers/unbind", {fingerprint: card.fingerprint});
    toast(result.ok ? `${card.agent} unbound` : "Unbind failed", result.ok ? [card.replaces ? "This session asks again only by its own caller_bind." : "Its agent asks again with a new key."] : fail(result), result.ok);
    bindsLeft(result.ok ? [card.fingerprint] : []);
  }

  /**
   * @param {string[]} gone the fingerprints the hub bound or unbound: their Bind cards leave the deck at once and
   * the others sign only what still waits, a read still under way is read again (matchView.epoch) and the deck is read
   * anew; none only redraws the deck.
   */
  function bindsLeft(gone) {
    if (gone.length) {
      matchView.epoch += 1;
      const bindings = matchFeed.served.bindings.filter((row) => !gone.includes(row.fingerprint));
      matchFeed.served = {...matchFeed.served, bindings};
      matchView.cards = [...bindCards(bindings), ...matchView.cards.filter((card) => card.kind !== "bind")];
      fetchMatch();
    }
    drawMatch(true);
  }
