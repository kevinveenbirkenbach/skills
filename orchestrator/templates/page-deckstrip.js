  const deckKind = (card) => ((card.github ? GitHubInbox.KINDS[card.kind] : MATCH_KINDS[card.kind]) || [card.kind])[0];

  /**
   * @param {Object} one a DeckDots.strip() token.
   * @returns {HTMLElement} its button (297): the 🔑 for the release card, else the card agent's rings (ringedFace())
   * with its rank plate (342, AvatarBadge.SIZES.small), pulsing while the card's own work runs (387), and without a
   * verdict dot, since left of the centre means decided and right of it open (310, decision 11), the verdict named in
   * its label; its words in its own tooltip, which wins over its rings' and ends in their rank title once the rank
   * library has drawn it. A
   * click brings its card to the front, a decided card's or the key's the release card, which holds every decision.
   */
  function deckToken(one) {
    const look = one.key ? h("span", {class: "match-deck-key-face", "aria-hidden": "true"}, "🔑") : ringedFace(one.agent || "-", false, {named: false, px: AvatarBadge.SIZES.small});
    if (one.running) {
      workingFace(look);
    }
    const role = one.turn < 0 ? "match-deck-done" : one.key ? "match-deck-key" : "match-deck-dot";
    const tipped = look.getAttribute("data-tip") ? look : look.querySelector("[data-tip]");
    const label = revealed(one.running ? `${one.label} · its work runs` : one.label);
    const tip = [label, tipped && tipped.getAttribute("data-tip")].filter(Boolean).join(" · ");
    return h("button", {type: "button", class: `match-deck-token ${role}`, "data-card": one.id, "data-kind": one.kind || null, "data-risk": one.risk || null, "data-turn": String(one.turn), "data-ring": one.ring,
      ...(one.blocked ? {"data-blocked": ""} : {}), ...(one.current ? {"aria-current": "true"} : {}), "aria-label": label, "data-tip": tip, on: {click: () => {
        toFront(one.turn < 0 ? RELEASE : one.id);
        drawMatch(true);
      }}}, look);
  }

  /**
   * @param {Object[]} deal the dealt undecided cards in deck order.
   * @param {string[]} rotation the shown deck from the front on.
   * @returns {HTMLElement|null} the deck strip under the buttons (297), replacing the dot row of 244: the current
   * token big in the centre, the decided cards to its left, the newest first in the DOM so that it sits nearest the
   * centre, the coming ones and the 🔑 token to its right, no digits, the counts in its tooltip; a side wraps the
   * tokens that do not fit whole onto a hidden row (393 decision 5); the scrolling rail of the full size mode holds every
   * avatar of the deck (354 decision 2); null with no card or while the next cards are
   * hidden.
   */
  function deckStrip(deal, rotation) {
    if (!rotation.length || !peeksShown()) {
      return null;
    }
    const done = [...matchView.decisions.values()].map((decision) => ({card: decision.card, verdict: decision.verdict}));
    const found = DeckDots.strip(deal, rotation, done, deckKind, RELEASE, matchView.decisions.size, fullSize() ? Infinity : DeckDots.SIDE);
    const known = new Map([...deal, ...done.map((decision) => decision.card)].map((card) => [card.id, card]));
    const risky = (one) => (known.has(one.id) ? {...one, risk: MatchRisk.riskOf(known.get(one.id)), running: known.get(one.id).running === true} : {...one, risk: ""});
    const side = (name, tokens) => h("ol", {class: "match-deck-side", "data-side": name}, tokens.map((one) => h("li", {}, deckToken(risky(one)))));
    return h("nav", {class: "match-dots match-deck-dots match-deck-strip", "aria-label": `Deck: ${found.tip}`, "data-tip": found.tip},
      side("done", [...found.done].reverse()), h("div", {class: "match-deck-now"}, found.current ? deckToken(risky(found.current)) : null), side("coming", found.coming));
  }

  /**
   * @param {Element} token a deck strip token.
   * @returns {boolean} whether it shows whole inside its side, which wraps a token that does not fit onto a row
   * outside its box (393 decision 5); the current token always shows.
   */
  function stripShown(token) {
    const side = token.closest(".match-deck-side");
    if (!side) {
      return true;
    }
    const [box, edge] = [token.getBoundingClientRect(), side.getBoundingClientRect()];
    return box.top >= edge.top - 1 && box.bottom <= edge.bottom + 1 && box.left >= edge.left - 1 && box.right <= edge.right + 1;
  }

  /**
   * @param {Element} root the Match stack before a redraw.
   * @returns {Map<string, Object>} {x, current, box, node} of every shown deck strip token (stripShown()) by its
   * data-card: its centre x, whether it is the current one, its client rect and the token itself.
   */
  const stripSpots = (root) => new Map([...root.querySelectorAll(".match-deck-strip .match-deck-token:not(.match-deck-ghost)")].filter(stripShown).map((token) => {
    const box = token.getBoundingClientRect();
    return [token.dataset.card, {x: box.left + box.width / 2, current: token.getAttribute("aria-current") === "true", box, node: token}];
  }));

  /**
   * @param {Element|null} strip the deck strip just drawn.
   * @param {Map<string, Object>} was stripSpots() before the redraw.
   * Glides each shown token from its old place (DeckDots.glide()): the strip moves left as the deck moves on, a skipped
   * card leaves at the left edge and comes in from the right behind the 🔑; a token that left the strip or its shown
   * row from the left half, the oldest decided one that no longer fits among them, leaves past the left edge as a copy
   * (DeckDots.exit()); nothing moves under reduced motion.
   */
  function glideStrip(strip, was) {
    if (!strip || !strip.isConnected || !was.size || calm.matches || typeof strip.animate !== "function") {
      return;
    }
    const edge = strip.getBoundingClientRect();
    const kept = new Set();
    [...strip.querySelectorAll(".match-deck-token")].filter(stripShown).forEach((token) => {
      kept.add(token.dataset.card);
      const box = token.getBoundingClientRect();
      const move = DeckDots.glide(was.get(token.dataset.card), {x: box.left + box.width / 2, current: token.getAttribute("aria-current") === "true"}, edge.left, edge.right);
      if (move) {
        token.animate(move.frames, {duration: move.duration, easing: "ease-in-out"});
      }
    });
    [...was].filter(([id, spot]) => !kept.has(id) && spot.node && spot.x < edge.left + edge.width / 2).forEach(([, spot]) => {
      const ghost = spot.node.cloneNode(true);
      ghost.classList.add("match-deck-ghost");
      ghost.removeAttribute("data-card");
      ghost.setAttribute("aria-hidden", "true");
      ghost.tabIndex = -1;
      ghost.style.left = `${Math.round(spot.box.left - edge.left)}px`;
      ghost.style.top = `${Math.round(spot.box.top - edge.top)}px`;
      strip.append(ghost);
      const move = DeckDots.exit(spot.x, edge.left);
      const gone = () => vanish(ghost);
      ghost.animate(move.frames, {duration: move.duration, easing: "ease-in", fill: "forwards"}).finished.then(gone, gone);
    });
  }

  /**
   * @param {Element|null} strip the deck strip just drawn.
   * In full-size mode, where the strip is the left rail (354) and every redraw draws it new at its top, scrolls the
   * rail to the nearest edge that shows the current token whole; the page itself never scrolls.
   */
  function stripScroll(strip) {
    const now = strip && strip.isConnected && strip.closest('.match-stack[data-full="true"]') ? strip.querySelector('.match-deck-token[aria-current="true"]') : null;
    if (!now) {
      return;
    }
    const [edge, box] = [strip.getBoundingClientRect(), now.getBoundingClientRect()];
    strip.scrollTop += Math.min(0, box.top - edge.top) + Math.max(0, box.bottom - edge.bottom);
  }
