  const humanAvatars = new Map();
  let personDom = null;

  function humanMode() {
    const mode = stored(HumanAgents.STORE, "all");
    return HumanAgents.known(mode) ? mode : "all";
  }

  /**
   * @param {Object} next a /api/state answer.
   * @returns {Object} it with the confirmed people merged into the graph as nodes of the same shape, filtered by the
   * All / Human / Artificial toggle, and into people, so nameOf and agentKey resolve a person by name, GitHub login or
   * Matrix id.
   */
  function withHumans(next) {
    const humans = (next.humans && next.humans.people) || [];
    if (!next.graph || !next.graph.layout) {
      return next;
    }
    return {...next, graph: HumanAgents.merged(next.graph, humans, humanMode(), HUMAN, RINGS[RINGS.length - 1]), people: {...next.people, ...HumanAgents.names(humans)}};
  }

  const humanPeople = () => (state.humans && state.humans.people) || [];
  const matrixState = () => (state.humans && state.humans.matrix) || {ready: false, reason: "Matrix is not set up", t: null};
  const humanNode = (key) => humanPeople().find((node) => node.id === key) || null;

  /**
   * @param {string} login the GitHub login a card or board row names as its author.
   * @returns {string} the confirmed person's name with the login, else the login; the card's face resolves the same
   * person through agentKey.
   */
  function githubAuthor(login) {
    const node = HumanAgents.byAccount(humanPeople(), login);
    return node && node.label !== login ? `${node.label} (${login})` : String(login || "");
  }

  function setHumanMode(mode) {
    keep(HumanAgents.STORE, mode);
    state = withHumans(state);
    render(true);
  }

  function humanSwitch() {
    const mode = humanMode();
    return h("div", {class: "segmented human-switch", role: "group", "aria-label": "Agents shown"},
      HumanAgents.FILTERS.map(([id, label, glyph]) => h("button", {type: "button", class: "icon-only", "data-human": id, ...named(label, `${label}: ${id === "all" ? "people and artificial agents" : id === "human" ? "only people" : "only artificial agents"}`), "aria-pressed": String(mode === id), on: {click: () => setHumanMode(id)}}, icon(glyph))),
      h("button", {type: "button", class: "icon-only", "data-human": "people", ...named("People", "People: suggestions from GitHub and OpenProject, confirmed with your passkey"), on: {click: (event) => { const button = event.currentTarget; openPeople(() => button); }}}, icon("bi-person-plus")));
  }

  /**
   * @param {string} key a node id.
   * @returns {Element[]|null} the SVG parts of the person's picture, null while none is loaded, so the generated face
   * stays the fallback.
   */
  function humanArt(key) {
    if (!HumanAgents.isPerson(key)) {
      return null;
    }
    const url = humanAvatars.get(key);
    if (url === undefined) {
      fetchAvatar(key);
    }
    return url ? [s("image", {class: "human-avatar", href: url, x: 0, y: 0, width: Faces.SIZE, height: Faces.SIZE, preserveAspectRatio: "xMidYMid slice"})] : null;
  }

  faceArts.push(humanArt);

  async function fetchAvatar(key) {
    const node = humanNode(key);
    if (!node || !node.person.avatar) {
      return;
    }
    humanAvatars.set(key, null);
    try {
      const response = await fetch(`/api/humans/${encodeURIComponent(node.person.id)}/avatar`, {cache: "force-cache"});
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
    const fields = {person: node.person.id, text};
    const signed = await signedProof("/api/matrix/sign", fields, label);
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
    const signed = await signedProof("/api/humans/sign", payload, label);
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
      h("button", {type: "submit", class: "btn primary small", title: "Your passkey signs the person record"}, "Confirm with passkey"));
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
    openPopup("People", [
      popupHead(null, "People", h("span", {class: "muted"}, "Suggested from GitHub authors and OpenProject users; nothing is stored before your passkey confirms it")),
      h("div", {class: "popup-body people-body"}, h("h3", {}, "Suggestions"), list, h("h3", {}, "New person"), fresh),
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
    return node ? h("div", {class: "home-agent"}, h("div", {class: "who"}, face(node.id, true), h("span", {}, node.label)), personIds(node)) : null;
  }

  function personIds(node) {
    const ids = [["GitHub", node.person.github], ["OpenProject", node.person.openproject], ["Matrix", node.person.matrix]].filter(([, value]) => value);
    return h("p", {class: "muted person-ids"}, ids.map(([label, value]) => `${label} ${value}`).join(" · "));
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
      if (await matrixSend(key, text.value.trim())) {
        text.value = "";
      }
      send.disabled = false;
    });
    const history = h("div", {"aria-live": "polite"});
    const fields = {id: node.person.id, name: node.label, github: node.person.github, openproject: node.person.openproject, matrix: node.person.matrix};
    openPopup(node.label, [
      popupHead(face(key, true), node.label, h("span", {class: "muted"}, "Person")),
      h("div", {class: "popup-body", "data-item": `person:${node.person.id}`}, personIds(node),
        h("div", {class: "actions"}, h("span", {class: "spacer"}), btn("Remove …", "btn small ghost", () => personAct("remove", fields))),
        h("h3", {}, "Matrix"), history),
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
