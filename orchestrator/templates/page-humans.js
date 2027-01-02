  const humanAvatars = new Map();
  const PERSON_SEEDS = new Set(["github", "openproject", "matrix"]);
  let personDom = null;

  function scopeMode() {
    const mode = stored(HumanAgents.STORE, "all");
    return HumanAgents.known(mode) ? mode : "all";
  }

  /**
   * @param {Object} next a /api/state answer.
   * @returns {Object} it with the confirmed people merged into the graph as principals of the same shape, filtered by
   * the All / Internal / External toggle, and into people, so nameOf, agentKey and scopeOf resolve a principal by name,
   * GitHub login or Matrix id.
   */
  function withHumans(next) {
    const humans = (next.humans && next.humans.people) || [];
    const participants = (next.humans && next.humans.participants) || [];
    if (!next.graph || !next.graph.layout) {
      return next;
    }
    const graph = HumanAgents.merged(next.graph, humans, scopeMode(), HUMAN, RINGS, participants);
    return {...next, graph, people: {...next.people, ...HumanAgents.names([...humans, ...HumanAgents.participantNodes(participants)])}};
  }

  const humanPeople = () => (state.humans && state.humans.people) || [];
  const humanParticipants = () => (state.humans && state.humans.participants) || [];
  const matrixState = () => (state.humans && state.humans.matrix) || {ready: false, reason: "Matrix is not set up", t: null};
  const humanNode = (key) => humanPeople().find((node) => node.id === key) || null;

  /**
   * @param {string} login the GitHub login a card or board row names as its author.
   * @returns {Object|null} the confirmed person whose record names that login, null for an author no person holds.
   */
  const githubPerson = (login) => HumanAgents.byAccount(humanPeople(), login);

  /**
   * @param {string} key an agent key or a person's key.
   * @returns {Object|null} its state.belts entry (311): a person's under the belt key the hub hands with it
   * (person.belt.key), so the key rule lives in the hub alone, an agent's under its name; null while none is
   * computed, for a person without a key, and for an agent whose name reads a human's entry.
   */
  const beltHeld = (key) => {
    const node = HumanAgents.isPerson(key) ? humanNode(key) : null;
    const held = node ? state.belts[node.person.belt.key] : state.belts[nameOf(key)];
    return !held || (!node && key !== HUMAN && held.pool !== "agents") ? null : held;
  };

  /**
   * @param {string} key an agent key or a person's key.
   * @returns {Object|null} its beltHeld() entry as AvatarRings' belt {id, label}, the label marked "(override)" when
   * the operator set it and "(last known)" when it was computed while a repository's commits were unknown (partial);
   * null without one.
   */
  const beltOf = (key) => {
    const held = beltHeld(key);
    if (!held) {
      return null;
    }
    const marked = held.override ? " (override)" : held.partial ? " (last known)" : "";
    return {id: held.belt.toLowerCase(), label: `${held.belt}${marked}`};
  };

  /**
   * @param {string} login the GitHub login a card or board row names as its author.
   * @returns {string} the confirmed person's name with the login, else the login; the card's face resolves the same
   * person through agentKey.
   */
  function githubAuthor(login) {
    const node = githubPerson(login);
    return node && node.label !== login ? `${node.label} (${login})` : String(login || "");
  }

  function setScopeMode(mode) {
    keep(HumanAgents.STORE, mode);
    state = withHumans(state);
    render(true);
  }

  const SCOPE_HINTS = {all: "every principal", internal: "the operator, the agents and the crew", external: "outside contributors and Matrix users, marked by a dashed ring"};

  function scopeSwitch() {
    const mode = scopeMode();
    return h("div", {class: "segmented scope-switch", role: "group", "aria-label": "Principals shown"},
      HumanAgents.FILTERS.map(([id, label, glyph]) => h("button", {type: "button", class: "icon-only", "data-scope-filter": id, ...named(label, `${label}: ${SCOPE_HINTS[id]}`), "aria-pressed": String(mode === id), on: {click: () => setScopeMode(id)}}, icon(glyph))),
      h("button", {type: "button", class: "icon-only", "data-scope-filter": "principals", ...named("Principals", "Principals: suggestions from GitHub and OpenProject, confirmed with your passkey"), on: {click: (event) => { const button = event.currentTarget; openPeople(() => button); }}}, icon("bi-person-plus")));
  }

  /**
   * @param {string} key a node id.
   * @returns {string|null} the name of the principal the key stands for when its picture comes from its accounts (the
   * operator, a confirmed person or an unmapped participant), null for a session, whose generated face stays.
   */
  function humanLabel(key) {
    if (key === HUMAN) {
      return HUMAN;
    }
    if (HumanAgents.isPerson(key)) {
      const node = humanNode(key);
      return node ? node.label : null;
    }
    const row = HumanAgents.isParticipant(key) ? humanParticipants().find((entry) => HumanAgents.participantId(entry) === key) : null;
    return row ? row.label : null;
  }

  const PLATE = {r: 0.39, drop: 0.02};
  const LIGHT_INK_BELOW = 0.2;

  /**
   * @param {string} hex a #rrggbb colour.
   * @returns {number} its WCAG relative luminance, 0 for black to 1 for white.
   */
  const luminance = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
    .map((part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4))
    .reduce((sum, part, index) => sum + part * [0.2126, 0.7152, 0.0722][index], 0);

  /**
   * @param {string} key a node id.
   * @param {string} label the principal's name.
   * @returns {Element[]} the initials in the look of the generated faces: Faces.of()'s darker backing disc behind a
   * lighter plate of Faces.colour(), no outline, the letters dark on a light plate and light on a dark one
   * (data-ink), whichever reads with more contrast.
   */
  function initialsArt(key, label) {
    const middle = Faces.SIZE / 2;
    const [tag, back] = Faces.of(key).parts[0];
    const plate = Faces.colour(key);
    const centre = middle + Faces.SIZE * PLATE.drop;
    return [s(tag, {...back, class: "human-back"}),
      s("circle", {class: "human-circle", cx: middle, cy: centre, r: Faces.SIZE * PLATE.r, fill: plate}),
      s("text", {class: "human-initials", "data-ink": luminance(plate) < LIGHT_INK_BELOW ? "light" : "dark", x: middle, y: centre, "text-anchor": "middle", "dominant-baseline": "central"}, HumanAgents.initials(label))];
  }

  /**
   * @param {string} key a node id.
   * @returns {Element[]|null} the SVG parts of the principal's picture the hub serves from its own origin, initialsArt()
   * while none is loaded, null for a session, whose generated face stays.
   */
  function humanArt(key) {
    const label = humanLabel(key);
    if (label === null) {
      return null;
    }
    const url = humanAvatars.get(key);
    if (url === undefined) {
      fetchAvatar(key);
    }
    if (url) {
      return [s("image", {class: "human-avatar", href: url, x: 0, y: 0, width: Faces.SIZE, height: Faces.SIZE, preserveAspectRatio: "xMidYMid slice"})];
    }
    return initialsArt(key, label);
  }

  faceArts.push(humanArt);

  /**
   * @param {string} key a node id.
   * @returns {string|null} the hub's own URL of the human's cached picture: the operator's, a person's by its id, an
   * unmapped participant's by the picture key the hub hands with it; null while the hub keeps none.
   */
  function avatarUrl(key) {
    if (key === HUMAN) {
      return state.humans && state.humans.operator && state.humans.operator.avatar ? "/api/humans/operator/avatar" : null;
    }
    if (HumanAgents.isParticipant(key)) {
      const row = humanParticipants().find((entry) => HumanAgents.participantId(entry) === key);
      return row && row.avatar ? `/api/humans/${encodeURIComponent(row.avatar)}/avatar` : null;
    }
    const node = HumanAgents.isPerson(key) ? humanNode(key) : null;
    return node && node.person.avatar ? `/api/humans/${encodeURIComponent(node.person.id)}/avatar` : null;
  }

  function drawOperatorAvatar() {
    const button = document.getElementById("operator-avatar");
    if (button) {
      button.replaceChildren(AvatarRings.wrap(face(HUMAN, false), principalRings(HUMAN), false));
    }
  }

  async function fetchAvatar(key) {
    const url = avatarUrl(key);
    if (!url) {
      return;
    }
    humanAvatars.set(key, null);
    try {
      const response = await fetch(url, {cache: "no-cache"});
      if (!response.ok) {
        return;
      }
      humanAvatars.set(key, URL.createObjectURL(await response.blob()));
    } catch {
      return;
    }
    for (const art of document.querySelectorAll(`[data-face="${CSS.escape(key)}"] .face-art`)) {
      art.replaceChildren(...humanArt(key));
    }
  }

  function matrixNote(value) {
    if (!HumanAgents.isPerson(value)) {
      return "";
    }
    const matrix = matrixState();
    return matrix.ready ? "" : matrix.reason || "Matrix is not set up";
  }

  async function matrixSend(key, text) {
    const node = humanNode(key);
    const label = `Matrix to ${node ? node.label : key}`;
    if (!node) {
      toast(`${label}: not sent`, ["No confirmed person of that id"], false);
      return false;
    }
    if (matrixNote(key)) {
      toast(`${label}: not sent`, [matrixNote(key)], false);
      return false;
    }
    const fields = {person: node.person.id, user: node.person.matrix, text};
    const signed = await signedProof("/api/matrix/sign", fields, label, undefined, [SignItems.items.matrix(fields.person, fields.user, text)]);
    if (!signed) {
      return false;
    }
    const result = await sendJson("/api/matrix", {...fields, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return false;
    }
    toast(`${label}: queued`, ["The host client sends it to the direct room within 30 seconds."], true);
    await load();
    return true;
  }

  async function personAct(action, fields) {
    const label = action === "add" ? `Confirm ${fields.name}` : `Remove ${fields.name}`;
    const payload = {action, id: "", name: "", github: "", openproject: "", matrix: "", ...fields};
    const signed = await signedProof("/api/humans/sign", payload, label, undefined, [SignItems.items.person(payload.action, payload.id, payload)]);
    if (!signed) {
      return false;
    }
    const result = await sendJson("/api/humans", {...payload, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return false;
    }
    toast(`${label}: done`, [], true);
    await load();
    return true;
  }

  function personForm(seed, done) {
    const field = (name, label, value, hint) => h("label", {}, label, h("input", {class: "field", type: "text", name, value, placeholder: hint, "data-history": "person"}));
    const form = h("form", {class: "person-form"},
      field("name", "Name", seed.name, "Shown name"),
      field("github", "GitHub", seed.github, "login"),
      field("openproject", "OpenProject", seed.openproject, "user id"),
      field("matrix", "Matrix", seed.matrix, "@name:server"),
      h("button", {type: "submit", class: "btn primary small", title: "Your passkey signs the principal record"}, "Confirm with passkey"));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fields = Object.fromEntries(["name", "github", "openproject", "matrix"].map((name) => [name, form.elements[name].value.trim()]));
      if (await personAct("add", fields)) {
        done();
      }
    });
    return form;
  }

  function suggestionRow(row, holder) {
    const open = () => holder.replaceChildren(personForm(row, () => openPeople(null)));
    return h("li", {class: "person-suggestion", "data-github": row.github, "data-openproject": row.openproject},
      h("div", {class: "row"}, h("strong", {}, revealed(row.name)), row.sources.map((source) => pill(source === "github" ? "GitHub" : "OpenProject", "neutral")),
        row.items ? h("span", {class: "muted"}, `${row.items} items`) : null, h("span", {class: "spacer"}), btn("Confirm …", "btn small soft", open)),
      holder);
  }

  async function openPeople(anchor) {
    const list = h("div", {"aria-live": "polite"}, h("p", {class: "muted"}, "Loading suggestions …"));
    const fresh = h("div", {});
    openPopup("Principals", [
      popupHead(null, "Principals", h("span", {class: "muted"}, "Suggested from GitHub authors and OpenProject users; a new principal starts external, nothing is stored before your passkey confirms it")),
      h("div", {class: "popup-body people-body"}, h("h3", {}, "Suggestions"), list, h("h3", {}, "New principal"), fresh),
    ], anchor);
    fresh.replaceChildren(personForm({name: "", github: "", openproject: "", matrix: ""}, () => openPeople(null)));
    const result = await fetch("/api/humans", {cache: "no-store"}).then((response) => (response.ok ? response.json() : null)).catch(() => null);
    if (!result) {
      list.replaceChildren(h("p", {class: "muted"}, "Suggestions unreadable."));
      return;
    }
    list.replaceChildren(result.suggestions.length
      ? h("ul", {class: "mini people-suggestions"}, result.suggestions.map((row) => suggestionRow(row, h("div", {}))))
      : h("p", {class: "muted"}, "No suggestion: every sampled author and OpenProject user is confirmed or none is sampled yet."));
  }

  /**
   * @param {string} id a person record's id.
   * @returns {Element|null} the person pinned to Home: face, name and linked accounts; null once the record is gone.
   */
  function personTile(id) {
    const node = humanNode(`${HumanAgents.PREFIX}${id}`);
    return node ? h("div", {class: "home-agent"}, h("div", {class: "who"}, ringedFace(node.id, true), h("span", {}, node.label)), personIds(node)) : null;
  }

  function personIds(node) {
    return h("p", {class: "muted person-ids"}, node.person.identities.map((row) => `${HumanAgents.KINDS[row.kind] || row.kind} ${row.value}`).join(" · "));
  }

  /**
   * @param {string} action assign or release.
   * @param {Object} fields {identity, value, person}; person is ignored for release.
   * @returns {Promise<boolean>} whether the hub changed the mapping after the operator's passkey signed it.
   */
  async function identityAct(action, fields) {
    const shown = `${HumanAgents.KINDS[fields.identity] || fields.identity} ${fields.value}`;
    const label = action === "assign" ? `Map ${shown}` : `Release ${shown}`;
    const payload = {action, identity: fields.identity, value: fields.value, person: action === "assign" ? fields.person : ""};
    const signed = await signedProof("/api/humans/identities/sign", payload, label, undefined, [SignItems.items.identity(payload.action, payload.identity, payload.value, payload.person)]);
    if (!signed) {
      return false;
    }
    const result = await sendJson("/api/humans/identities", {...payload, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return false;
    }
    toast(`${label}: done`, [], true);
    await load();
    return true;
  }

  /**
   * @param {Object} seed {identity, value, person} the form starts with.
   * @param {Function} done runs once the mapping is stored.
   * @returns {Element} the form that maps one identity to one confirmed person.
   */
  function identityForm(seed, done) {
    const kind = h("select", {class: "field", name: "identity", "aria-label": "Identity kind"}, Object.entries(HumanAgents.KINDS).map(([id, label]) => h("option", {value: id, ...(id === seed.identity ? {selected: true} : {})}, label)));
    const value = h("input", {class: "field", type: "text", name: "value", value: seed.value, placeholder: "e-mail, login or id", "aria-label": "Identity", "data-history": "identity"});
    const person = h("select", {class: "field", name: "person", "aria-label": "Person"}, humanPeople().map((node) => h("option", {value: node.person.id, ...(node.person.id === seed.person ? {selected: true} : {})}, node.label)));
    const form = h("form", {class: "identity-form"}, kind, value, person,
      h("button", {type: "submit", class: "btn primary small", title: "Your passkey signs the mapping"}, "Map with passkey"));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (value.value.trim() && person.value && await identityAct("assign", {identity: kind.value, value: value.value.trim(), person: person.value})) {
        done();
      }
    });
    return form;
  }

  const ROLE_NAMES = {operator: "Operator", agent: "Agent", guest: "Guest"};
  const principalLine = (node) => `${HumanAgents.SCOPES[HumanAgents.scopeOf(node)]} · ${(node.roles || []).map((role) => ROLE_NAMES[role] || role).join(", ")}`;

  /**
   * @param {Object} node a confirmed person's principal node.
   * @returns {Element} the folded sheet that changes its scope and roles; the hub keeps the change only after the
   * operator's passkey signed exactly it.
   */
  function principalForm(node) {
    const scope = h("select", {class: "field", name: "scope", "aria-label": "Scope"}, Object.entries(HumanAgents.SCOPES).map(([id, label]) => h("option", {value: id, ...(id === HumanAgents.scopeOf(node) ? {selected: true} : {})}, label)));
    const roles = Object.entries(ROLE_NAMES).map(([id, label]) => h("label", {class: "principal-role"}, h("input", {type: "checkbox", name: "roles", value: id, checked: (node.roles || []).includes(id)}), label));
    const form = h("form", {class: "principal-form", "data-principal": node.person.id}, scope, h("span", {class: "principal-roles", role: "group", "aria-label": "Roles"}, roles),
      h("button", {type: "submit", class: "btn primary small", title: "Your passkey signs the scope and roles"}, "Change with passkey"));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const picked = Object.keys(ROLE_NAMES).filter((id) => form.querySelector(`input[name="roles"][value="${id}"]`).checked);
      const fields = {id: node.person.id, scope: scope.value, roles: picked};
      const label = `Principal ${node.label}`;
      const signed = await signedProof("/api/humans/principal/sign", fields, label, undefined, [SignItems.items.principal(fields.id, fields.scope, fields.roles)]);
      if (!signed) {
        return;
      }
      const result = await sendJson("/api/humans/principal", {...fields, proof: signed.proof});
      if (!result.ok || !result.data) {
        toast(`${label} failed`, fail(result), false);
        return;
      }
      toast(`${label}: ${principalLine(result.data)}`, [], true);
      await load();
      closePopup();
    });
    return h("details", {class: "principal-sheet"}, h("summary", {}, "Scope and roles …"), form);
  }

  function identityRows(node) {
    return h("ul", {class: "mini person-identities"}, node.person.identities.map((row) => h("li", {class: "row", "data-identity": `${row.kind}:${row.value}`},
      h("span", {}, `${HumanAgents.KINDS[row.kind] || row.kind} `, h("strong", {}, revealed(row.value))), h("span", {class: "spacer"}),
      iconBtn("bi-x-lg", "Release", "btn small ghost", () => identityAct("release", {identity: row.kind, value: row.value}), `Release ${row.value} from ${node.label}: your passkey signs it`))));
  }

  /**
   * @param {string} key a participant's node id (HumanAgents.participantId()).
   * @param {Function} [anchor] gives the element the popover points at.
   * @param {Function} [closed] runs once the popover closes.
   */
  function openParticipant(key, anchor, closed) {
    const row = humanParticipants().find((entry) => HumanAgents.participantId(entry) === key);
    if (!row) {
      return;
    }
    const kindLabel = HumanAgents.KINDS[row.kind] || row.kind;
    const seed = {name: row.label, github: "", openproject: "", matrix: "", [row.kind]: row.value};
    const mapping = humanPeople().length
      ? identityForm({identity: row.kind, value: row.value, person: ""}, () => closePopup())
      : h("p", {class: "muted"}, "No confirmed principal yet: confirm one first.");
    const fresh = PERSON_SEEDS.has(row.kind) && !(row.kind === "openproject" && row.value.includes("@")) ? h("details", {}, h("summary", {}, "New principal …"), personForm(seed, () => closePopup())) : null;
    openPopup(row.label, [
      popupHead(ringedFace(key, true), row.label, h("span", {class: "muted"}, `${kindLabel} · ${HumanAgents.SCOPES[HumanAgents.scopeOf(row)]} · not mapped`)),
      h("div", {class: "popup-body", "data-item": key}, h("p", {class: "muted"}, `${kindLabel} ${row.value} · seen in ${row.sources.join(", ")}`),
        h("h3", {}, "Map to a principal"), mapping, fresh),
    ], anchor, closed);
  }

  function drawPerson() {
    if (!personDom) {
      return;
    }
    const node = humanNode(personDom.key);
    const rows = node ? node.matrix : [];
    personDom.note.textContent = node && node.person.matrix ? matrixNote(personDom.key) : "No Matrix id: confirm the person again with one to message them.";
    personDom.history.replaceChildren(rows.length
      ? h("div", {}, rows.map((row) => h("div", {class: `bubble ${row.direction === "out" ? "mine" : "theirs"}`, "data-matrix": row.direction},
        h("span", {class: "muted"}, `${row.direction === "out" ? HUMAN : node.label} · `, when(row.created_ts)), row.direction === "out" ? pill(row.status, row.status === "sent" ? "ok" : row.status === "queued" || row.status === "running" ? "neutral" : "bad") : null,
        mentionNodes(row.text))))
      : h("p", {class: "muted"}, "No Matrix messages yet."));
  }

  /**
   * @param {string} key the person's node id.
   * @param {Function} [anchor] gives the element the popover points at.
   * @param {Function} [closed] runs once the popover closes.
   */
  function openPerson(key, anchor, closed) {
    const node = humanNode(key);
    if (!node) {
      return;
    }
    const text = h("textarea", {"aria-label": `Matrix message to ${node.label}`, placeholder: `Matrix message to ${node.label} …`, "data-history": "matrix", maxlength: 20000});
    const send = h("button", {type: "submit", class: "btn primary small icon-only", ...named("Send", "Send through Matrix: your passkey signs the message, the host client sends it")}, icon("bi-send"));
    const note = h("p", {class: "muted matrix-note", role: "status"});
    const form = h("form", {class: "popup-form person-send"}, text, h("div", {class: "actions"}, note, h("span", {class: "spacer"}), send));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!text.value.trim()) {
        return;
      }
      send.disabled = true;
      const sent = text.value;
      if (await matrixSend(key, sent.trim())) {
        text.value = unsent(text.value, sent);
      }
      send.disabled = false;
    });
    const history = h("div", {"aria-live": "polite"});
    const fields = {id: node.person.id, name: node.label, github: node.person.github, openproject: node.person.openproject, matrix: node.person.matrix};
    openPopup(node.label, [
      popupHead(ringedFace(key, true), node.label, h("span", {class: "muted principal-line"}, principalLine(node))),
      h("div", {class: "popup-body", "data-item": `person:${node.person.id}`}, personIds(node),
        h("p", {class: "muted"}, "The hub keeps your talks with this person by mail and Matrix until you remove them, which deletes these talks; only the lines in the Stream and the audit log stay."),
        h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Remove …", "btn small ghost", () => personAct("remove", fields))),
        principalForm(node),
        principalSheet(node),
        externalSheet(node),
        h("h3", {}, "Identities"), identityRows(node), identityForm({identity: "git_email", value: "", person: node.person.id}, () => closePopup()),
        h("h3", {}, "Matrix"), matrixState().ready ? null : connectForm("matrix", "Matrix homeserver", ""), history),
      node.person.matrix ? form : note,
    ], anchor, () => {
      personDom = null;
      if (closed) {
        closed();
      }
    });
    personDom = {key, note, history};
    drawPerson();
  }
