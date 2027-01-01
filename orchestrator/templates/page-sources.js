  const SRC_POLL = 3000;
  const SRC_WANT = 60;
  const srcView = {data: null, at: 0, busy: false, timer: 0, key: "", wanted: 0};

  /**
   * Reads /api/sources: the source jobs per PR, issue or work package and the details the runner read for the popup.
   */
  async function fetchSrc() {
    if (srcView.busy) {
      return;
    }
    srcView.busy = true;
    try {
      const response = await fetch("/api/sources", {cache: "no-store"});
      if (response.ok) {
        srcView.data = await response.json();
      }
    } catch {
      ui.offline = true;
    }
    srcView.at = nowSeconds();
    srcView.busy = false;
  }

  /**
   * @param {string[]} keys the rows a popup shows.
   * Asks the hub to have the runner read their body, version and comment thread; read-only, no signature.
   */
  async function wantSrcDetails(keys) {
    srcView.wanted = nowSeconds();
    await sendJson("/api/sources/want", {keys});
  }

  /**
   * @param {Object} one a SourceEdit item.
   * @returns {Promise<boolean>} whether the hub queued it for the host runner after one passkey signature; a drop held
   * back by the undo window shows the undo clock, whose Undo refuses the job before the runner claims it.
   */
  async function signSrc(one) {
    const label = SourceEdit.lineOf(one);
    const signed = await proofFor([one], label, undefined, [SignItems.items.source(one)]);
    if (signed === null) {
      return false;
    }
    const result = await sendJson("/api/sources/actions", {items: [one], proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label}: not sent`, fail(result), false);
      return false;
    }
    const [id] = result.data.jobs;
    if (result.data.due) {
      undoClock(`source:${id}`, label, result.data.due, fetchSrc, async (close) => {
        const back = await send(`/api/sources/undo/${encodeURIComponent(id)}`, "", "application/json");
        close();
        toast(back.ok ? `Undone: ${label}` : "Too late: already in effect", back.ok ? [] : fail(back), back.ok);
        await fetchSrc();
      });
    } else {
      toast(`Signed: ${label}`, [SourceEdit.needsAllow(one) ? "The host asks for Allow on the desktop first; the popup shows the result." : "The host runner writes it; the popup shows the result."], true);
    }
    await fetchSrc();
    return true;
  }

  /**
   * @param {Object} row the dropped GitHub or work package row; a collector card moves its work package only.
   * @param {string} column the FLOW column it was dropped on.
   * Signs the mapped status (SourceEdit.dropPlan()) or names why the column refuses the drop.
   */
  async function dropSrc(row, column) {
    const op = opView.data || {statuses: []};
    const plan = SourceEdit.dropPlan(row, column, {columns: OpenProjectInbox.standing(op.statuses, opOverrides()), statuses: op.statuses, words: Object.fromEntries(Kanban.FLOW), now: nowSeconds(), undo: settings.undo || 0});
    if (!plan.item) {
      toast(`${row.task}: not moved`, [revealed(plan.reason)], false);
      return;
    }
    await signSrc(plan.item);
  }

  /**
   * @param {Object} row a GitHub or work package board row.
   * @returns {Function} its dragstart: the board's cells take it as a source drop.
   */
  function srcDrag(row) {
    return (event) => {
      event.stopPropagation();
      kanban.dragging = {task: row.task, mode: "source", row};
      event.dataTransfer.setData(KANBAN_DRAG, row.task);
      event.dataTransfer.effectAllowed = "move";
    };
  }

  /**
   * @param {Object} field a SourceEdit.fieldsOf() entry.
   * @param {*} value its value now.
   * @returns {Object} {node, read}: its input, select or checkbox and how to read its value back.
   */
  function srcInput(field, value) {
    const op = opView.data || {};
    const label = {"aria-label": field.label, "data-source-field": field.key};
    const choose = (options, chosen, cast) => {
      const choices = SourceEdit.choicesOf(options, chosen);
      const node = h("select", {class: "field", ...label}, h("option", {value: ""}, "none"), choices.map(([id, name]) => h("option", {value: String(id), selected: String(id) === String(chosen)}, revealed(name))));
      return {node, read: () => (node.value === "" ? null : cast(node.value)), words: () => choices.filter(([id]) => String(id) === node.value).map(([, name]) => name).join("")};
    };
    if (field.type === "textarea") {
      const node = h("textarea", {class: "field src-body", rows: 8, ...label, "data-history": "source-body"}, value || "");
      return {node, read: () => node.value, words: () => node.value};
    }
    if (field.type === "list") {
      const node = h("input", {type: "text", class: "field", ...label, "data-history": "source-list", value: SourceEdit.listText(value || [])});
      FullText.tip(node, 'Parted by commas; one that holds a comma stands in quotes: "a, b"');
      return {node, read: () => SourceEdit.listOf(node.value), words: () => node.value};
    }
    if (field.type === "bool" && (value === null || value === undefined)) {
      return choose([[true, "yes"], [false, "no"]], value, (text) => text === "true");
    }
    if (field.type === "bool") {
      const node = h("input", {type: "checkbox", ...label, checked: value === true || value === "true"});
      return {node, read: () => node.checked, words: () => (node.checked ? "yes" : "no")};
    }
    if (["date", "number"].includes(field.type)) {
      const node = h("input", {type: field.type, class: "field", ...label, "data-no-history": "date or number picker", value: value === null || value === undefined ? "" : String(value)});
      return {node, read: () => (field.type === "number" && node.value !== "" ? Number(node.value) : node.value), words: () => node.value};
    }
    if (field.type === "state" || field.type === "select") {
      return choose(field.values.map((entry) => [entry, entry]), value, (text) => text);
    }
    if (field.type === "status") {
      return choose((op.statuses || []).map((entry) => [entry.id, entry.name]), value, Number);
    }
    if (field.type === "version") {
      return choose((op.versions || []).map((entry) => [entry.id, entry.name]), value, Number);
    }
    if (field.type === "user") {
      return choose((op.users || []).map((entry) => [entry.id, entry.name]), value, Number);
    }
    const node = h("input", {type: "text", class: "field", ...label, "data-history": "source-field", value: value === null || value === undefined ? "" : String(value)});
    return {node, read: () => (field.key === "milestone" && !node.value.trim() ? null : node.value), words: () => node.value};
  }

  /**
   * @param {Object|null} found SourceEdit.lastJob() of the row.
   * @returns {HTMLElement[]} the status of its last write and, after a conflict, both versions side by side: yours,
   * which nothing wrote, and the source's now.
   */
  function srcStatus(found) {
    if (!found) {
      return [];
    }
    const tone = found.busy ? "info" : found.status === "done" ? "ok" : "bad";
    const head = h("p", {class: "src-state", "data-src-status": found.status}, pill(`${found.action}: ${found.status}`, tone), " ", revealed(found.conflict ? "The source changed since the popup opened; nothing was written." : found.output.split("\n").pop() || ""));
    if (!found.conflict) {
      return [head];
    }
    const cell = (value) => h("td", {}, h("code", {}, revealed(typeof value === "string" ? value : JSON.stringify(value))));
    return [head, h("table", {class: "matrix src-conflict", "aria-label": "Both versions"}, h("thead", {}, h("tr", {}, h("th", {scope: "col"}, "Field"), h("th", {scope: "col"}, "Yours"), h("th", {scope: "col"}, "Source now"))),
      h("tbody", {}, found.conflict.fields.map((entry) => h("tr", {"data-conflict": entry.field}, h("th", {scope: "row"}, entry.field), cell(entry.yours), cell(entry.theirs)))))];
  }

  /**
   * @param {Object|null} detail the details of the row.
   * @returns {HTMLElement} its comment thread, oldest first, or why it is not in yet.
   */
  function srcThread(detail) {
    if (!detail) {
      return h("p", {class: "muted"}, "Reading the comment thread on the host …");
    }
    if (detail.error) {
      return h("p", {class: "muted"}, revealed(`Not read: ${detail.error}`));
    }
    return detail.comments.length ? h("ol", {class: "src-thread"}, detail.comments.map((entry) => h("li", {}, h("strong", {}, revealed(entry.author || "?")), " ", h("span", {class: "muted"}, revealed(entry.created)), h("p", {}, revealed(entry.body))))) : h("p", {class: "muted"}, "No comment yet.");
  }

  /**
   * @param {Object} row the row the popup shows.
   * @returns {Object[]} every other board row a link may reach: agent tasks, PRs, issues and work packages.
   */
  function srcCandidates(row) {
    const others = boardOthers().filter((entry) => SourceEdit.sourceOf(entry));
    return [...state.tasks.filter(Kanban.onBoard), ...others].filter((entry) => entry.task !== row.task);
  }

  /**
   * @param {Object} row the row the popup shows.
   * @returns {HTMLElement} the link picker of requirement 153: Link writes the link where its sources keep it, Unlink
   * removes the same spots after the host Allow.
   */
  function srcLinks(row) {
    const candidates = srcCandidates(row);
    const pick = h("select", {class: "field", "aria-label": "Link to", "data-src-link": row.task}, h("option", {value: ""}, "Link to …"), candidates.map((entry) => h("option", {value: entry.task}, revealed(`${entry.task} · ${entry.title || ""}`))));
    const act = (unlink) => async () => {
      const other = candidates.find((entry) => entry.task === pick.value);
      if (!other) {
        toast("Link: nothing picked", ["Pick a PR, issue, work package or agent task first."], false);
        return;
      }
      const plan = SourceEdit.linkPlan(row, other, unlink);
      if (plan.reason) {
        toast(`${unlink ? "Unlink" : "Link"}: not possible`, [plan.reason], false);
      } else if (plan.task) {
        await changeTasks([plan.task], `${unlink ? "Unlink" : "Link"} ${plan.task.task}: ${plan.task.argv[3]}`, null);
      } else {
        await signSrc(plan.item);
      }
    };
    return h("div", {class: "actions src-links", role: "group", "aria-label": "Links"}, pick,
      h("button", {type: "button", class: "btn small soft", "data-src-action": "link", ...named("Link", "Link: OP#<id>, owner/name#<n> or Closes #<n> written at the sources, a task reference in the register"), on: {click: act(false)}}, icon("bi-link-45deg"), "Link"),
      h("button", {type: "button", class: "btn small ghost", "data-src-action": "unlink", ...named("Unlink", "Unlink: removes the same spots again; the host asks for Allow"), on: {click: act(true)}}, icon("bi-x-lg"), "Unlink"));
  }

  /**
   * @param {Object} row a GitHub or work package board row (a collector shows its work package).
   * @param {Function} anchor the card the popup points at.
   * Opens the task popup of requirement 151 for a source row: every editable field, Save as one signed job, the comment
   * thread with a reply, the link picker and, for a work package, Delete; the runner reads body, version and thread.
   * The read details swap each field together with its mic frame: micSweep() drops a frame whose mic belongs to another
   * field, and a new field put inside the old frame went with it. Save compares what the inputs held at first with
   * what they hold now, never with the source: an input nobody touched is not sent, however it shows its value. One a
   * person typed into before the details came keeps its text and is compared with the details (SourceEdit.arrived()).
   */
  function srcSelect(row, anchor) {
    const key = SourceEdit.rowKey(row);
    const schema = opView.data ? opView.data.schema : {};
    const detailOf = () => (srcView.data && srcView.data.details ? srcView.data.details[key] || null : null);
    const fields = SourceEdit.fieldsOf(row, schema);
    let start = SourceEdit.valuesOf(row, detailOf(), fields);
    const inputs = new Map(fields.map((field) => [field.key, srcInput(field, start.values[field.key])]));
    const status = h("div", {class: "src-status", "aria-live": "polite"}, srcStatus(SourceEdit.lastJob(srcView.data, key)));
    const thread = h("div", {class: "src-thread-box"}, srcThread(detailOf()));
    const waiting = h("p", {class: "muted src-wait", "aria-live": "polite"}, start.full ? "" : "Reading the body and the version on the host; Save waits for them.");
    const values = () => Object.fromEntries([...inputs].map(([field, input]) => [field, input.read()]));
    let opened = values();
    const save = async () => {
      if (!start.full) {
        toast("Save: waits", ["The host has not read the body and the version yet."], false);
        return;
      }
      const changes = SourceEdit.diff(opened, values());
      if (!Object.keys(changes).length) {
        toast("Save: nothing changed", [], false);
        return;
      }
      await signSrc(SourceEdit.editItem(row, start.version, changes));
    };
    const reply = h("textarea", {class: "field src-reply", rows: 3, "aria-label": "Reply", "data-history": "comment"});
    const answer = async () => {
      const sent = reply.value;
      if (sent.trim() && (await signSrc(SourceEdit.commentItem(row, sent)))) {
        reply.value = unsent(reply.value, sent);
      }
    };
    const remove = SourceEdit.sourceOf(row) === "openproject" ? h("button", {type: "button", class: "btn small ghost", "data-src-action": "delete", ...named("Delete", `Delete ${row.task}: the host asks for Allow`), on: {click: () => signSrc(SourceEdit.item("delete", "openproject", SourceEdit.targetOf(row), "", {}, null))}}, icon("bi-trash"), "Delete") : null;
    const form = h("div", {class: "src-form"}, fields.map((field) => h("label", {class: "src-field", "data-field": field.key}, h("span", {class: "muted"}, revealed(field.label)), inputs.get(field.key).node)));
    const take = (found) => {
      start = SourceEdit.valuesOf(row, found, fields);
      const typed = SourceEdit.diff(opened, values());
      const said = [];
      const read = fields.map((field) => {
        const input = inputs.get(field.key);
        const fresh = srcInput(field, start.values[field.key]);
        const value = fresh.read();
        if (field.key in typed) {
          const late = SourceEdit.arrived(field, opened[field.key], typed[field.key], value, fresh.words());
          if (late.ahead) {
            input.node.setRangeText(late.ahead, 0, 0, "preserve");
          }
          said.push(late.said);
        } else {
          (micFramed(input.node) ? input.node.parentElement : input.node).replaceWith(fresh.node);
          inputs.set(field.key, fresh);
        }
        return [field.key, value];
      });
      opened = Object.fromEntries(read);
      waiting.replaceChildren(revealed(said.filter(Boolean).join(" ")));
    };
    const refresh = async () => {
      if (nowSeconds() - srcView.wanted > SRC_WANT / 2) {
        await wantSrcDetails([key]);
      }
      await fetchSrc();
      const found = detailOf();
      if (!start.full && found && SourceEdit.valuesOf(row, found, fields).full) {
        take(found);
      }
      fadeSwap(status, srcStatus(SourceEdit.lastJob(srcView.data, key)));
      fadeSwap(thread, [srcThread(found)]);
    };
    const open = h("a", {class: "btn small ghost", href: row.url, target: "_blank", rel: "noopener noreferrer", ...named("Open at the source", `Open ${row.task} at its source`)}, icon("bi-box-arrow-up-right"), "Open");
    openPopup(row.task, [popupHead(icon(SourceEdit.sourceOf(row) === "github" ? "bi-github" : "bi-kanban"), revealed(row.title), h("code", {class: "task-id"}, revealed(row.task))), h("div", {class: "popup-body src-popup", "data-src": key},
      status, waiting, form,
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small", "data-src-action": "save", ...named("Save", "Save: one passkey signature, one job the host runner writes; a source that changed meanwhile shows both versions"), on: {click: save}}, icon("bi-check2"), "Save"), remove, open),
      h("h3", {}, "Comments"), thread, reply,
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small soft", "data-src-action": "reply", ...named("Reply", "Reply: one passkey signature; it lands in the item's comment thread"), on: {click: answer}}, icon("bi-reply"), "Reply")),
      h("h3", {}, "Links"), srcLinks(row))], anchor, () => {
      window.clearInterval(srcView.timer);
      srcView.key = "";
    });
    window.clearInterval(srcView.timer);
    srcView.key = key;
    srcView.wanted = 0;
    refresh();
    srcView.timer = window.setInterval(refresh, SRC_POLL);
  }

  /**
   * @returns {Object} {repos, projects}: the sampled repositories an issue may be created in and the ticked
   * OpenProject projects a work package may be created in.
   */
  function srcPlaces() {
    const data = githubView.data || {};
    const repos = [...new Set([...(data.prs || []), ...(data.issues || [])].map((entry) => entry.repo))].sort();
    const op = opView.data || {host: {projects: []}, discovered: {projects: []}};
    const ticked = new Set(op.host ? op.host.projects : []);
    const projects = ((op.discovered || {}).projects || []).filter((entry) => ticked.has(entry.id));
    return {repos, projects};
  }

  /**
   * Opens the empty popup of New: a repository or project picker, the title and the text; Create signs one job that
   * creates an issue or a work package, which the next sampler run brings onto the board.
   */
  function srcNew() {
    const places = srcPlaces();
    const choices = [...places.repos.map((repo) => [`github|${repo}`, `GitHub: ${repo}`]), ...places.projects.map((entry) => [`openproject|${entry.id}`, `OpenProject: ${entry.name}`])];
    const where = h("select", {class: "field", "aria-label": "Where", "data-src-new": "place"}, choices.map(([value, label]) => h("option", {value}, revealed(label))));
    const title = h("input", {type: "text", class: "field", "aria-label": "Title", "data-history": "source-field", "data-src-new": "title"});
    const body = h("textarea", {class: "field src-body", rows: 6, "aria-label": "Text", "data-history": "source-body", "data-src-new": "body"});
    const create = async () => {
      const [source, place] = where.value.split("|");
      if (!source || !title.value.trim()) {
        toast("New: not sent", ["Pick a repository or project and write a title."], false);
        return;
      }
      const values = source === "github" ? {title: title.value, body: body.value} : {subject: title.value, description: body.value};
      if (await signSrc(SourceEdit.createItem(source, source === "github" ? {repo: place} : {project: Number(place)}, values))) {
        closePopup();
      }
    };
    openPopup("New", [popupHead(icon("bi-plus-lg"), "New issue or work package", h("span", {class: "muted"}, "Created at the source, on the board after the next sampler run")), h("div", {class: "popup-body src-popup", "data-src": "new"},
      choices.length ? where : h("p", {class: "muted"}, "No sampled repository and no ticked OpenProject project yet."), title, body,
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small", "data-src-action": "create", ...named("Create", "Create: one passkey signature, one job the host runner runs"), on: {click: create}}, icon("bi-plus-lg"), "Create")))], null, null);
  }

  /**
   * @returns {HTMLElement} New of the Tasks toolbar.
   */
  function srcNewButton() {
    return h("button", {type: "button", class: "btn small soft", id: "task-new", ...named("New", "New: an issue in a picked repository or a work package in a picked project"), on: {click: srcNew}}, icon("bi-plus-lg"), h("span", {class: "tool-word"}, "New"));
  }
