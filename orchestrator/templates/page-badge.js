  const rankTops = {keys: [], top: 0};

  /**
   * @param {string} agent an agent name or session id, HUMAN for the operator.
   * @param {string|null} parent the parent agent's name or session id of a subagent, "" or null for an agent.
   * @returns {Object} rankPlace() of the agent by its rankName(), the operator as Rank.OPERATOR.
   */
  const rankFor = (agent, parent) => rankPlace(agent === HUMAN ? Rank.OPERATOR : rankName(agent), parent ? rankName(parent) : "");

  /**
   * @returns {number} the highest rank number among the agents that exist, agentNames(), which sizes the digits of
   * every label (312, decision 2); kept until state.graph, state.agent_order, state.claims or state.people changes.
   */
  const rankTop = () => {
    const keys = [state.graph, state.agent_order, state.claims, state.people];
    if (keys.some((key, at) => key !== rankTops.keys[at])) {
      Object.assign(rankTops, {keys, top: Math.max(0, ...agentNames().map((name) => rankFor(name, "").number))});
    }
    return rankTops.top;
  };

  /**
   * @param {Element} box the rings of a face too small for a badge, marked by rankTip().
   * @returns {Element} box whose tooltip names its rank by Rank.title() (312, decision 6): ahead of the rings' words,
   * which keep the belt last, in its data-tip and aria-label while the rings are named, else as its quiet data-tip
   * alone, the holder naming the avatar.
   */
  const rankTipped = (box) => {
    const title = Rank.title(rankBook.lib, rankFor(box.getAttribute("data-rank-agent"), box.getAttribute("data-rank-parent")), rankTop());
    const rings = box.getAttribute("aria-label");
    const tip = rings ? `${title} · ${rings}` : title;
    box.setAttribute("data-tip", tip);
    if (rings) {
      box.setAttribute("aria-label", tip);
    }
    return box;
  };

  /**
   * @param {Element} box a ranked face in its rings, ringsOf()'s.
   * @param {string} who the agent's name or session id, HUMAN for the operator.
   * @param {string} [parent] the parent agent of a subagent.
   * @returns {Element} box marked with its agent, rankTipped() at once when the rank library is loaded, else kept for
   * rankDrain().
   */
  const rankTip = (box, who, parent) => {
    build(box, {"data-rank-agent": who, "data-rank-parent": parent || null}, []);
    if (rankBook.lib) {
      return rankTipped(box);
    }
    rankBook.waiting.add(box);
    return box;
  };

  /**
   * @param {string} who a ranked agent's name or session id, HUMAN for the operator.
   * @param {Element} box its face in its rings, ringsOf()'s.
   * @param {boolean} big whether the face is the big one.
   * @param {Object} look ringedFace()'s look, its badge, px, parent and named read here.
   * @returns {Element} the avatar with its rank badge where the view has room for it (312): a span.agent-avatar whose
   * data-rank-place, AvatarBadge.place() of look.badge at the face's size, has the stylesheet put rankBadge() as the
   * shield on the agent detail's face, in its own column beside the face in the agent priority list, or over the
   * bottom right of a stamp or of any face above AvatarBadge.SIZES.small; a face of that size or less is box alone,
   * its tooltip naming the rank (rankTip()).
   */
  const badgedAvatar = (who, box, big, look) => {
    const place = AvatarBadge.place(look.badge, AvatarBadge.sizeOf(look.badge, big, look.px));
    if (place === AvatarBadge.PLACES.none) {
      return rankTip(box, who, look.parent);
    }
    const shape = place === AvatarBadge.PLACES.shield ? Rank.SHAPES.detail : Rank.SHAPES.avatar;
    return h("span", {class: "agent-avatar", "data-rank-place": place}, box, rankBadge(who, shape, look.parent || "", look.named !== false));
  };

  /**
   * @param {string} name the agent of a card, "-" or "" for none.
   * @param {Function} draw agentFace for a face that opens the agent, ringedFace inside a holder that opens it itself.
   * @returns {HTMLElement} the card's stamp (312, decisions 5, 7 and 10): draw()'s face at AvatarBadge.SIZES.stamp with
   * its rank badge over its bottom right, inside a span.avatar-stamp that keeps the face's room at the start of the
   * card's head while the stylesheet sets the face's centre on the top edge of the card around it and its left edge at
   * the card's left padding.
   */
  const stampFace = (name, draw) => h("span", {class: "avatar-stamp"}, draw(name, false, {badge: AvatarBadge.CONTEXTS.stamp}));
