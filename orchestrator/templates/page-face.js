  const faceArts = [];

  /**
   * @param {string} key an agent key or a person's key.
   * @returns {Array} [view, parts]: a faceArts answer drawn over the whole 0 0 Faces.SIZE Faces.SIZE box, else the
   * generated face in Faces.of()'s view, a circle its backing disc parts[0] covers, so the art fills a round avatar (310).
   */
  const faceDrawn = (key) => {
    const art = faceArts.reduce((found, draw) => found || draw(key), null);
    if (art) {
      return [`0 0 ${Faces.SIZE} ${Faces.SIZE}`, art];
    }
    const made = Faces.of(key);
    return [made.view, made.parts.map(([tag, attrs]) => s(tag, attrs))];
  };
  const faceParts = (key) => faceDrawn(key)[1];

  /**
   * @param {string} key an agent key or a person's key.
   * @param {number} r the radius of the graph node circle the face sits in.
   * @returns {SVGElement} faceParts() mapped from the 0 0 Faces.SIZE Faces.SIZE box onto that circle, inside a g.face-fit
   * whose --node-r the stylesheet reads to end the face where the circle's steady stroke begins.
   */
  const nodeFace = (key, r) => s("g", {class: "face-fit", "--node-r": r}, s("g", {class: "face-art", transform: `translate(${-r} ${-r}) scale(${(2 * r) / Faces.SIZE})`}, faceParts(key)));
  const speaker = () => {
    const now = speech.current || speech.item;
    return now && now.who ? now : null;
  };
  const talking = (key) => Boolean(speaker() && speaker().who === key);
  let modeRows = {view: null, rows: new Map()};

  /**
   * @param {string} who an agent name or session id.
   * @returns {Object|null} its state.agent_modes row (283), the worst of its running sessions; null for a human, "-"
   * or an agent without a running session.
   */
  const modeRow = (who) => {
    const view = state.agent_modes;
    if (!view || !isAgent(who)) {
      return null;
    }
    if (modeRows.view !== view) {
      modeRows = {view, rows: AgentMode.index(view)};
    }
    const key = agentKey(who);
    return AgentMode.find(modeRows.rows, [who, key, nameOf(key), labelOf(key)]);
  };

  /**
   * @param {?string} name an agent as an open card or its answer names it, which can be the older name it was bound under.
   * @returns {?string} the name its window carries now, by state.renamed, with name behind it in brackets, since a
   * window takes any title and only name was bound by a passkey; name alone when the hub cannot tell whose it is.
   */
  const calledNow = (name) => (state.renamed && Object.hasOwn(state.renamed, name) ? `${state.renamed[name]} (${name})` : name);

  /**
   * @param {string} name an agent as calledNow() takes it.
   * @param {function(string): HTMLElement} link draws an agent by the name its window carries.
   * @returns {HTMLElement} that drawing, with name in brackets behind it where the window carries another one.
   */
  const agentNow = (name, link) => {
    if (calledNow(name) === name) {
      return link(name);
    }
    const now = state.renamed[name];
    const drawn = link(now);
    drawn.append(h("span", {class: "muted agent-bound"}, revealed(` (${name})`)));
    ["aria-label", "data-tip", "title"].filter((tip) => drawn.hasAttribute(tip)).forEach((tip) => {
      drawn.setAttribute(tip, drawn.getAttribute(tip).replace(now, () => revealed(calledNow(name))));
    });
    return drawn;
  };
  const face = (who, big) => {
    const key = agentKey(who);
    const mode = modeRow(who);
    const [view, parts] = faceDrawn(key);
    return h("span", {class: `avatar${big ? " big" : ""}${talking(key) ? " speaking" : ""}`, "data-face": key, "data-mode-tone": mode ? mode.tone : null, "data-from-hub": (people()[key] || {}).from_hub ? "" : null, "data-scope": HumanAgents.scopeNote(people()[key]) ? HumanAgents.EXTERNAL : null, "aria-hidden": "true"},
      s("svg", {class: "face-art", viewBox: view, focusable: "false"}, parts));
  };
  const rankBook = {lib: null, claims: null, order: null, people: null, held: [], places: new Map(), waiting: new Set()};

  /**
   * @param {...string} names the names, session ids or keys one agent goes by now, empty ones skipped.
   * @returns {string} the name state.agent_order holds for it, by agentRank(), the same match the Agent priority page
   * makes; its current name when the order holds none.
   */
  const rankName = (...names) => {
    const known = names.filter(Boolean);
    const at = agentRank(...known);
    return at < 0 ? nameOf(agentKey(known[0] || "")) : state.agent_order[at];
  };

  /**
   * @param {string} name an agent's rankName(), Rank.OPERATOR for the operator.
   * @param {string} parent the parent agent's rankName() of a subagent, "" for an agent.
   * @returns {Object} Rank.place() of it against state.claims, each held by the rankName() of its holder, and
   * state.agent_order; kept until either or state.people changes.
   */
  const rankPlace = (name, parent) => {
    if (rankBook.claims !== state.claims || rankBook.order !== state.agent_order || rankBook.people !== state.people) {
      const held = state.claims.map((claim) => ({...claim, agent: claim.now || claim.agent ? rankName(claim.now, claim.agent) : ""}));
      Object.assign(rankBook, {claims: state.claims, order: state.agent_order, people: state.people, held, places: new Map()});
    }
    const id = `${name}\u0000${parent}`;
    if (!rankBook.places.has(id)) {
      rankBook.places.set(id, Rank.place({claims: rankBook.held, order: rankBook.order, agent: name, parent}));
    }
    return rankBook.places.get(id);
  };

  /**
   * @param {Element} slot a rankBadge() slot.
   * @returns {Element} slot holding the badge of its data-agent and data-parent, each by its rankName(), in its
   * data-shape, drawn by the loaded rank library without the native title; the badge's title is the slot's quiet
   * tooltip, and its aria-label too unless data-named is "false", where the holder names the avatar and the slot is
   * hidden from assistive technology.
   */
  const drawRank = (slot) => {
    const rank = rankFor(slot.getAttribute("data-agent"), slot.getAttribute("data-parent"));
    const {svg, title} = Rank.quiet(Rank.badge(rankBook.lib, rank, slot.getAttribute("data-shape"), rankTop()));
    slot.replaceChildren(nonced(svg));
    if (slot.getAttribute("data-named") === "false") {
      slot.setAttribute("aria-hidden", "true");
    } else {
      slot.setAttribute("role", "img");
      slot.setAttribute("aria-label", title);
    }
    slot.setAttribute("data-tip", title);
    return slot;
  };

  /**
   * @param {string} name an agent name or session id, HUMAN for the operator.
   * @param {string} shape a Rank.SHAPES value, "" for Rank.SHAPES.avatar.
   * @param {string} parent the parent agent's name or session id of a subagent, "" for an agent.
   * @param {boolean} named false when the holder names the avatar itself.
   * @returns {Element} the slot of its rank badge (309), drawn at once when the rank library is loaded, else kept for
   * rankDrain(), in the document or not.
   */
  const rankBadge = (name, shape, parent, named) => {
    const slot = h("span", {class: "rank-badge-slot", "data-agent": name, "data-parent": parent || null, "data-shape": shape || null, "data-named": named ? null : "false"});
    if (rankBook.lib) {
      return drawRank(slot);
    }
    rankBook.waiting.add(slot);
    return slot;
  };

  /**
   * @param {Object} lib the loaded rank library module.
   * @returns {Element[]} every slot rankBadge() and every rings rankTip() kept while the library loaded, done now.
   */
  const rankDrain = (lib) => {
    rankBook.lib = lib;
    const drawn = [...rankBook.waiting].map((held) => (held.getAttribute("data-rank-agent") === null ? drawRank(held) : rankTipped(held)));
    rankBook.waiting.clear();
    return drawn;
  };

  /**
   * @returns {Promise} the rank library loaded once from the hub, then rankDrain().
   */
  const rankBoot = () => Rank.library().then(rankDrain);

  const ranked = (who) => who === HUMAN || (isAgent(who) && !HumanAgents.isPerson(agentKey(who)) && !HumanAgents.isParticipant(agentKey(who)));

  /**
   * @param {string} who an agent name or session id, a person's key, HUMAN for the operator.
   * @returns {Object} AvatarRings' input for it (310): priority absolute for the operator, else its agentPriority(),
   * look that profile's ring colour and line style as queue.py lists them (305, decision 9); isolation external for an
   * external principal, else its modeRow() isolation, unknown without one.
   */
  const principalRings = (who) => {
    const key = agentKey(who);
    const mode = modeRow(who);
    const isolation = HumanAgents.scopeNote(people()[key]) ? "external" : mode ? mode.isolation : "unknown";
    const priority = who === HUMAN ? "absolute" : agentPriority(nameOf(key));
    return {priority, look: QueueTab.profileLook(queueTab.data, priority), isolation, probe: mode ? mode.probe : "", belt: beltOf(key)};
  };

  /**
   * @param {string} who an agent name or session id, a person's key, HUMAN for the operator.
   * @param {Element} plain its face().
   * @param {Object} look ringedFace()'s look.
   * @returns {Element} plain inside AvatarRings' three rings (310): look.rings when given, else principalRings(), named
   * in its tooltip unless look.named is false; "-" stays bare.
   */
  const ringsOf = (who, plain, look) => {
    if (look.rings) {
      return AvatarRings.wrap(plain, look.rings, look.named !== false);
    }
    if (!isAgent(who) && who !== HUMAN) {
      return plain;
    }
    return AvatarRings.wrap(plain, principalRings(who), look.named !== false);
  };

  /**
   * @param {string} who an agent name or session id, HUMAN for the operator.
   * @param {boolean} big whether to draw the big avatar.
   * @param {Object} [look] {rings, named, badge, px, parent}, each optional: rings AvatarRings' input in place of
   * principalRings(), which rings a face of no agent too; named false when the caller names the avatar itself, its
   * rings then unnamed and its rank only a quiet tooltip; badge the view's AvatarBadge.CONTEXTS value; px the size a
   * view's stylesheet renders the face at apart from AvatarBadge.SIZES; parent the parent agent of a subagent.
   * @returns {Element} the one avatar component (305, 309, 312): the face in its rings (ringsOf()) with its rank badge
   * where the view has room (badgedAvatar()); the operator wears both (310), "-", a person, a participant and a face
   * outside a document carry no badge.
   */
  const ringedFace = (who, big, look = {}) => {
    const plain = face(who, big);
    if (!plain || !plain.ownerDocument) {
      return plain;
    }
    const box = ringsOf(who, plain, look);
    if (!ranked(who)) {
      return box;
    }
    return badgedAvatar(who, box, big, look);
  };

  /**
   * @param {Element} box a ringedFace(), or an element around one, such as a stampFace() or an agentLink().
   * @returns {Element} box, its avatar with the one inward pulse (381, 387) laid over the picture, which would hide an
   * inset shadow of the avatar's own.
   */
  const workingFace = (box) => {
    (box.matches(".avatar") ? box : box.querySelector(".avatar")).append(h("span", {class: "avatar-pulse is-working"}));
    return box;
  };
