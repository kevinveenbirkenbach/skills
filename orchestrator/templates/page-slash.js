  const SLASH_LIMIT = 8;
  const SLASH_FRESH = 60000;
  const SLASH_FIELDS = "textarea[data-skills], input[data-skills]";
  const SLASH_TOKEN = /(^|\s)\/([A-Za-z0-9:_.-]*)$/;
  const SLASH_LISTS = {skill: "Skills", agent: "Agents", task: "Tasks", history: "Sent messages", answers: "Earlier answers"};
  const SLASH_RECALLS = {
    history: {rows: (query) => sentMatch(sentRead(), query, sentShown), any: () => sentRead().length, none: "No sent message matches.", empty: "No sent message yet: what you send from this browser lists here."},
    answers: {rows: (query, field) => answerMatch(answerRead(historyKind(field)), query), any: (field) => answerRead(historyKind(field)).length, none: "No earlier answer matches.", empty: "No earlier answer yet: what you send or save in a field of this kind lists here."},
  };
  const slashRecalled = (kind) => Object.hasOwn(SLASH_RECALLS, kind);
  const SLASH_GAP = 8;
  const slash = {skills: [], fetched: 0, loading: null, bound: new WeakSet(), box: null, field: null, shown: [], active: 0, token: null, kind: ""};
  const slashOpen = () => Boolean(slash.box);
  const slashOn = (field) => slashOpen() && slash.field === field;

  /**
   * @param {Array<{name: string, description: string, source: string}>} skills the rows /api/skills serves.
   * @param {string} prefix what follows the "/", case ignored.
   * @param {string} repo the repository the field's agent or card works in, "" for none.
   * @returns {Array} at most SLASH_LIMIT rows, one per name: names that start with prefix before names that hold it,
   * then the repository's own skills, then by name.
   */
  function slashRank(skills, prefix, repo) {
    const typed = prefix.toLowerCase();
    const hits = skills.map((skill) => ({skill, at: skill.name.toLowerCase().indexOf(typed)})).filter((hit) => hit.at >= 0);
    hits.sort((a, b) => Number(a.at !== 0) - Number(b.at !== 0) || Number(b.skill.source === repo) - Number(a.skill.source === repo) || a.skill.name.localeCompare(b.skill.name));
    const seen = new Set();
    return hits.map((hit) => hit.skill).filter((skill) => !seen.has(skill.name) && Boolean(seen.add(skill.name))).slice(0, SLASH_LIMIT);
  }

  /**
   * @param {string} text the field's value.
   * @param {number} caret where the caret stands.
   * @returns {Object|null} {start, prefix}: the "/" word the caret ends: a "/" at the start or after
   * whitespace, then skill name characters only; null inside a word or a path.
   */
  function slashToken(text, caret) {
    const found = SLASH_TOKEN.exec(text.slice(0, caret));
    return found ? {start: caret - found[2].length - 1, prefix: found[2]} : null;
  }

  /**
   * @returns {Object} {value, caret}: text with start up to caret replaced by word and a space.
   */
  function slashPlace(text, start, caret, word) {
    const head = `${text.slice(0, start)}${word} `;
    return {value: head + text.slice(caret), caret: head.length};
  }

  /**
   * @returns {Object} {value, caret}: text with the token up to caret replaced by "/<name> ".
   */
  function slashInsert(text, token, caret, name) {
    return slashPlace(text, token.start, caret, `/${name}`);
  }

  function slashLoad() {
    if (!slash.loading && Date.now() - slash.fetched > SLASH_FRESH) {
      slash.loading = fetch("/api/skills", {cache: "no-store"}).then((response) => (response.ok ? response.json() : {skills: []})).then((data) => {
        slash.skills = Array.isArray(data.skills) ? data.skills : [];
        slash.fetched = Date.now();
      }).catch(() => null).finally(() => {
        slash.loading = null;
        if (slash.field) {
          slashShow(slash.field);
        }
      });
    }
  }

  function slashClose() {
    if (slash.box) {
      slash.box.remove();
    }
    Object.assign(slash, {box: null, field: null, shown: [], active: 0, token: null, kind: ""});
  }

  /**
   * @param {HTMLElement} field a field slashBind() serves.
   * @returns {Object} {kind, token, shown}: the list the word at the caret opens: skills after "/", agents after "@",
   * register tasks after "#"; kind "" and no rows without such a word or with a selection.
   */
  function slashFind(field) {
    const caret = field.selectionStart;
    const skill = caret === field.selectionEnd ? slashToken(field.value, caret) : null;
    if (skill) {
      return {kind: "skill", token: skill, shown: slashRank(slash.skills, skill.prefix, field.dataset.skills)};
    }
    const mention = caret === field.selectionEnd ? Mentions.typed(field.value, caret) : null;
    if (!mention) {
      return {kind: "", token: null, shown: []};
    }
    return {kind: mention.kind, token: mention, shown: mention.kind === "agent" ? Mentions.rankAgents(mentionRoster(), mention.prefix) : Mentions.rankTasks(mentionTasks(), mention.prefix)};
  }

  /**
   * @param {Object} row a row of the open list.
   * @returns {Array} the option's title and its two lines: a skill's name and description, an agent's name and presence,
   * a task's id and title.
   */
  function slashFace(row) {
    if (slash.kind === "history") {
      const text = sentShown(row);
      return [text, h("strong", {}, text), h("span", {class: "muted"}, `${CLASSES[row.channel] || row.channel} · ${row.to === "*" ? "all" : row.to} · `, when(row.ts))];
    }
    if (slash.kind === "answers") {
      const text = sentShown(row);
      return [text, h("strong", {}, text), h("span", {class: "muted"}, `used ${row.count} × · `, when(row.last))];
    }
    if (slash.kind === "agent") {
      return [row.key, h("strong", {}, revealed(`@${row.name}`)), h("span", {class: "muted"}, `${Object.hasOwn(PRESENCE, row.state) ? PRESENCE[row.state][0] : "No presence"} · ${row.key.slice(0, 8)}`)];
    }
    if (slash.kind === "task") {
      return [row.task, h("strong", {}, `#${row.task}`), h("span", {class: "muted"}, revealed(titleOf(row)))];
    }
    return [row.source, h("strong", {}, `/${row.name}`), h("span", {class: "muted"}, row.description)];
  }

  function slashPick(field, row) {
    if (slash.kind === "history") {
      slashClose();
      composerRecall(composer.parts.get(field), row);
      return;
    }
    if (slash.kind === "answers") {
      slashClose();
      answerFill(field, row);
      return;
    }
    const caret = field.selectionStart;
    const word = slash.kind === "agent" ? `@${row.name}` : `#${row.task}`;
    const next = slash.kind === "skill" ? slashInsert(field.value, slash.token, caret, row.name) : slashPlace(field.value, slash.token.start, caret, word);
    if (slash.kind === "agent") {
      mentionKeep(field, word, `@${row.key}`);
    }
    field.value = next.value;
    field.setSelectionRange(next.caret, next.caret);
    field.dispatchEvent(new Event("input", {bubbles: true}));
    slashClose();
    field.focus();
  }

  function slashPaint() {
    if (!slash.shown.length) {
      const recall = SLASH_RECALLS[slash.kind];
      slash.box.replaceChildren(h("div", {role: "option", class: "slash-option", "data-kind": slash.kind, "aria-disabled": "true"}, h("span", {class: "muted"}, recall.any(slash.field) ? recall.none : recall.empty)));
      slash.field.removeAttribute("aria-activedescendant");
      return;
    }
    slash.box.replaceChildren(...slash.shown.map((row, index) => {
      const [title, ...lines] = slashFace(row);
      const option = h("div", {role: "option", class: "slash-option", id: `slash-option-${index}`, "data-kind": slash.kind, "aria-selected": String(index === slash.active), title}, ...lines);
      option.addEventListener("pointerdown", (event) => {
        event.preventDefault();
        slashPick(slash.field, row);
      });
      return option;
    }));
    slash.field.setAttribute("aria-activedescendant", `slash-option-${slash.active}`);
    if (slashRecalled(slash.kind)) {
      slash.box.children[slash.active].scrollIntoView({block: "nearest"});
    }
  }

  /**
   * @param {HTMLElement} field a field with a history: the composer's message field lists its sent messages, a comment
   * field its earlier answers, under it, or above it where the room below is short, filtered by the field's text.
   */
  function slashHistoryShow(field) {
    slash.shown = SLASH_RECALLS[slash.kind].rows(field.value, field);
    slash.active = Math.max(0, Math.min(slash.active, slash.shown.length - 1));
    slashPaint();
    const edge = field.getBoundingClientRect();
    const height = slash.box.getBoundingClientRect().height;
    const below = edge.bottom + 4 + height <= window.innerHeight - SLASH_GAP;
    slash.box.style.left = `${Math.max(SLASH_GAP, Math.min(edge.left, window.innerWidth - SLASH_GAP - Math.min(448, window.innerWidth - 2 * SLASH_GAP)))}px`;
    slash.box.style.top = `${Math.max(SLASH_GAP, below ? edge.bottom + 4 : edge.top - 4 - height)}px`;
  }

  /**
   * @param {HTMLElement} field a field with a history: Ctrl+R in it or its 🕘 opens the list of the composer's sent
   * messages or, for any other field, of the earlier answers.
   */
  function slashHistory(field) {
    const kind = composer.parts.has(field) ? "history" : "answers";
    slashClose();
    slash.box = h("div", {class: "slash-list", role: "listbox", "aria-label": SLASH_LISTS[kind]});
    document.body.append(slash.box);
    Object.assign(slash, {field, kind});
    slashHistoryShow(field);
    field.focus();
  }

  function slashShow(field) {
    if (slashRecalled(slash.kind) && slash.field === field) {
      slashHistoryShow(field);
      return;
    }
    slashLoad();
    const {kind, token, shown} = slashFind(field);
    if (!shown.length) {
      slashClose();
      slash.field = kind === "skill" && slash.loading ? field : null;
      return;
    }
    if (!slash.box || slash.field !== field || slash.kind !== kind) {
      slashClose();
      slash.box = h("div", {class: "slash-list", role: "listbox", "aria-label": SLASH_LISTS[kind]});
      document.body.append(slash.box);
    }
    const box = field.getBoundingClientRect();
    Object.assign(slash, {field, shown, token, kind, active: Math.min(slash.active, shown.length - 1)});
    slash.box.style.left = `${Math.max(8, Math.min(box.left, window.innerWidth - 8 - Math.min(448, window.innerWidth - 16)))}px`;
    slash.box.style.top = `${box.bottom + 4}px`;
    slashPaint();
  }

  function slashKeys(event, field) {
    if (!slash.box || slash.field !== field) {
      return;
    }
    const moves = {ArrowDown: 1, ArrowUp: -1};
    const count = slash.shown.length;
    if (Object.hasOwn(moves, event.key) && count) {
      slash.active = (slash.active + moves[event.key] + count) % count;
      slashPaint();
    } else if ((event.key === "Enter" || event.key === "Tab") && count) {
      slashPick(field, slash.shown[slash.active]);
    } else if (event.key === "Escape") {
      slashClose();
    } else {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
  }

  /**
   * @param {HTMLElement} field a text field whose text reaches an agent; data-skills names the repository of its agent or card.
   */
  function slashBind(field) {
    fieldMarkFollow(field);
    if (slash.bound.has(field)) {
      return;
    }
    slash.bound.add(field);
    field.setAttribute("aria-autocomplete", "list");
    field.addEventListener("input", () => slashShow(field));
    field.addEventListener("keydown", (event) => slashKeys(event, field));
    field.addEventListener("blur", () => window.setTimeout(() => slash.field === field && slashClose(), 0));
    fieldMarkBind(field);
  }

  /**
   * @param {HTMLElement} field a field with a history; one without data-skills, which slashBind() never serves, gets
   * the keys, the filter while typing and the close on blur of its history list here.
   */
  function slashListBind(field) {
    if (field.hasAttribute("data-skills")) {
      return;
    }
    field.addEventListener("keydown", (event) => slashKeys(event, field));
    field.addEventListener("input", () => slashOn(field) && slashHistoryShow(field));
    field.addEventListener("blur", () => window.setTimeout(() => slash.field === field && slashClose(), 0));
  }

  function slashWatch() {
    const sweep = () => document.querySelectorAll(SLASH_FIELDS).forEach(slashBind);
    sweep();
    new MutationObserver(sweep).observe(document.body, {childList: true, subtree: true});
  }
