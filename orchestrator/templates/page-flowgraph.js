  const flowView = {repo: "", from: "", to: "", drag: null};
  const FLOW_VERBS = {add: "Add edge", remove: "Remove edge", run: "Run now"};
  const FLOW_DONE = {add: "stored; the next run merges along it", remove: "removed", run: "queued; the host merges it within a minute"};
  const FLOW_RESULT_CHIPS = {
    merged: ["bi-sign-merge-right", "merged at the last run", "ok"],
    "up-to-date": ["bi-check2-circle", "up to date at the last run", "neutral"],
    waiting: ["bi-hourglass-split", "waiting: the target was busy", "neutral"],
    conflict: ["bi-exclamation-triangle", "conflict: nothing merged", "bad"],
  };
  const FLOW_MOVE = 6;

  async function fetchFlows() {
    const result = await getJson("/api/flows");
    tree.flows = result.ok && result.data && Array.isArray(result.data.edges) ? result.data : {edges: [], results: [], error: `/api/flows answered ${result.status}`};
  }

  function flowResultChip(edge) {
    const [name, label, tone] = FLOW_RESULT_CHIPS[edge.result] || ["bi-dash-circle", "no run yet", "neutral"];
    return chip(name, `${label}${edge.reason ? `: ${edge.reason}` : ""}`, tone);
  }

  function flowHint(edge) {
    const [, label] = FLOW_RESULT_CHIPS[edge.result] || [null, "no run yet"];
    const files = edge.files && edge.files.length ? `\nConflicting files:\n${edge.files.join("\n")}` : "";
    const behind = typeof edge.behind === "number" ? `\n${edge.behind} commits behind at the last run` : "";
    return `${edge.from} → ${edge.to}: ${label}${edge.reason ? `, ${edge.reason}` : ""}${behind}${files}\nClick: Remove or Run now`;
  }

  /**
   * @param {object} result the answer of a flow route as send() gives it.
   * @param {string} label the toast's subject.
   * @returns {boolean} whether it was the hub's refusal (409 with a reason), shown as a toast; nothing was signed then.
   */
  function flowRefused(result, label) {
    if (result.status !== 409 || !result.data || !result.data.reason) {
      return false;
    }
    toast(`${label}: refused`, [result.data.reason], false);
    return true;
  }

  /**
   * @param {string} action add, remove or run.
   * @param {string} repo the repository path.
   * @param {string} from the source branch.
   * @param {string} to the target branch.
   * @returns {Promise<boolean>} whether the hub took the change: /api/flows/sign first, so a refusal toasts before any
   * signature, then the operator's passkey over exactly that change, then /api/flows.
   */
  async function changeFlow(action, repo, from, to) {
    const label = `${FLOW_VERBS[action]}: ${from} → ${to}`;
    const fields = {action, repo, from, to};
    const signed = await signedProof("/api/flows/sign", fields, label, (result) => flowRefused(result, label), [SignItems.items.flow(action, repo, from, to)]);
    if (!signed) {
      return false;
    }
    const result = await sendJson("/api/flows", {...fields, proof: signed.proof});
    if (!result.ok || !result.data) {
      if (!flowRefused(result, label)) {
        toast(`${label} failed`, fail(result), false);
      }
      return false;
    }
    toast(`${label}: ${FLOW_DONE[action]}`, [], true);
    await fetchFlows();
    drawArtifacts();
    return true;
  }

  function flowSheet(repo, edge) {
    const act = (action) => () => {
      closeSheet();
      changeFlow(action, repo.path, edge.from, edge.to);
    };
    const files = edge.files || [];
    openSheet(`${edge.from} → ${edge.to}`, [
      h("div", {class: "states"}, flowResultChip(edge)),
      meta([["From", edge.from], ["To", edge.to], ["Repository", repo.name], ["Last run", edge.last_run ? absolute.format(stampOf(edge.last_run)) : ""],
        ["Behind", typeof edge.behind === "number" ? String(edge.behind) : ""], ["Added by", edge.by]]),
      commandChip(repo.path, "flow-repo-path"),
      files.length ? [h("h3", {}, "Conflicting files"), h("ul", {class: "flow-file-list"}, files.map((file) => h("li", {}, commandChip(file, "flow-file"))))] : null,
      h("div", {class: "actions flow-actions"},
        iconBtn("bi-play-fill", "Run now", "btn small", act("run"), `Run now: merge ${edge.from} into ${edge.to} on the host, signed with your passkey`),
        iconBtn("bi-trash3", "Remove", "btn small danger", act("remove"), `Remove: ${edge.from} no longer flows into ${edge.to}, signed with your passkey`)),
    ]);
  }

  function flowNode(repo, node, branch) {
    const lights = branch ? BranchLights.lights(branch) : [];
    const card = h("div", {
      class: "flow-node", "data-branch": node.name, "data-tone": lights.length ? BranchLights.worst(lights) : "neutral", "data-missing": branch ? null : "true",
      tabindex: 0, role: "button", "aria-label": `${node.name}: drag onto another branch to add an edge`, title: `${node.name}\nDrag onto another branch: add an edge from it into that branch`,
      on: {keydown: (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          artSelect(`branch:${repo.path}\u0000${node.name}`, card);
        }
      }},
    },
    h("span", {class: "flow-node-top"}, h("span", {class: "lights"}, lights.map(lightCell)), branch && branch.behind ? chip("bi-arrow-down-circle", `${branch.behind} commits behind`, "warn", branch.behind) : null,
      branch ? null : chip("bi-question-circle", "branch missing from the tree", "neutral")),
    h("strong", {class: "flow-name"}, node.name));
    card.style.left = `${node.x}px`;
    card.style.top = `${node.y}px`;
    card.style.width = `${FlowLayout.GRID.width}px`;
    card.style.height = `${FlowLayout.GRID.height}px`;
    return card;
  }

  function flowEdge(repo, edge, tip) {
    const d = FlowLayout.curve(edge);
    const open = () => flowSheet(repo, edge);
    return s("g", {
      class: "flow-edge", "data-edge": edge.id, "data-tone": edge.tone, "data-result": edge.result || "none", tabindex: 0, role: "button", "aria-label": `${edge.from} → ${edge.to}: ${(FLOW_RESULT_CHIPS[edge.result] || [null, "no run yet"])[1]}`,
      on: {click: open, keydown: (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          open();
        }
      }},
    }, s("title", {}, flowHint(edge)), s("path", {class: "flow-hit", d}), s("path", {class: "flow-line", d, "marker-end": `url(#${tip}-${edge.tone})`}));
  }

  function flowFiles(repo, edge) {
    const files = edge.files || [];
    const badge = h("button", {type: "button", class: "flow-files", "data-edge": edge.id, "data-full": `Conflicting files of ${edge.from} → ${edge.to}:\n${files.join("\n")}`,
      ...named(`${files.length} conflicting files`, `${files.length} conflicting files: click for the list, Remove and Run now`), on: {click: () => flowSheet(repo, edge)}},
    icon("bi-exclamation-triangle"), String(files.length));
    badge.style.left = `${(edge.x1 + edge.x2) / 2}px`;
    badge.style.top = `${(edge.y1 + edge.y2) / 2}px`;
    return badge;
  }

  /**
   * @param {HTMLElement} canvas the graph of one repository.
   * @param {object} repo the repository of the tree.
   * @param {SVGElement} ghost the dashed line that follows the pointer while a branch is dragged.
   * Wires dragging one branch onto another: the drop proposes the edge through changeFlow(); a press without a move
   * opens the branch's popup.
   */
  function flowDrag(canvas, repo, ghost) {
    const nodeAt = (event) => {
      const found = document.elementFromPoint(event.clientX, event.clientY);
      const node = found && found.closest(".flow-node");
      return node && canvas.contains(node) ? node : null;
    };
    const mark = (node) => {
      canvas.querySelectorAll(".flow-node[data-drop]").forEach((one) => one.removeAttribute("data-drop"));
      const drag = flowView.drag;
      if (node && drag && node.dataset.branch !== drag.from) {
        node.setAttribute("data-drop", FlowLayout.refusal((tree.flows && tree.flows.edges) || [], repo.path, drag.from, node.dataset.branch) ? "refused" : "ok");
      }
    };
    const move = (event) => {
      const drag = flowView.drag;
      drag.moved = drag.moved || Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > FLOW_MOVE;
      if (drag.moved) {
        const box = canvas.getBoundingClientRect();
        drag.node.setAttribute("data-drag", "true");
        ghost.setAttribute("x1", String(drag.start.x));
        ghost.setAttribute("y1", String(drag.start.y));
        ghost.setAttribute("x2", String(event.clientX - box.left));
        ghost.setAttribute("y2", String(event.clientY - box.top));
        ghost.setAttribute("visibility", "visible");
        mark(nodeAt(event));
      }
    };
    const end = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", drop);
      window.removeEventListener("pointercancel", end);
      if (flowView.drag) {
        flowView.drag.node.removeAttribute("data-drag");
      }
      flowView.drag = null;
      ghost.setAttribute("visibility", "hidden");
      mark(null);
    };
    const drop = (event) => {
      const drag = flowView.drag;
      const target = drag.moved ? nodeAt(event) : null;
      end();
      if (!drag.moved) {
        artSelect(`branch:${repo.path}\u0000${drag.from}`, drag.node);
      } else if (target && target.dataset.branch !== drag.from) {
        changeFlow("add", repo.path, drag.from, target.dataset.branch);
      }
    };
    canvas.addEventListener("pointerdown", (event) => {
      const node = event.button === 0 ? event.target.closest(".flow-node") : null;
      if (!node) {
        return;
      }
      event.preventDefault();
      if (flowView.drag) {
        flowView.drag.end();
      }
      flowView.drag = {from: node.dataset.branch, node, x: event.clientX, y: event.clientY, moved: false, start: {x: node.offsetLeft + node.offsetWidth, y: node.offsetTop + node.offsetHeight / 2}, end};
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", drop);
      window.addEventListener("pointercancel", end);
    });
  }

  /**
   * @param {object} repo the repository of the tree, or {name, path, branches: []} for one the tree no longer lists.
   * @param {Array<object>} edges its edges as /api/flows lists them.
   * @param {Array<string>} names the branches it shows besides those the edges name.
   * @param {number} index the section's place, which keeps its arrow markers' ids unique on the page.
   * @returns {HTMLElement} the section of one repository: its label and the layered graph, scrolling inside its frame.
   */
  function flowGroup(repo, edges, names, index) {
    const graph = FlowLayout.layout(names, edges);
    const branches = new Map(repo.branches.map((entry) => [entry.name, entry]));
    const tip = `flow-tip-${index}`;
    const ghost = s("line", {class: "flow-ghost", visibility: "hidden"});
    const svg = s("svg", {class: "flow-edges", viewBox: `0 0 ${graph.width} ${graph.height}`, width: graph.width, height: graph.height, role: "group", "aria-label": `Flow edges of ${repo.name}`},
      s("defs", {}, ["ok", "neutral", "bad"].map((tone) => s("marker", {id: `${tip}-${tone}`, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 8, markerHeight: 8, orient: "auto-start-reverse"},
        s("path", {class: "flow-tip", "data-tone": tone, d: "M0,0 L10,5 L0,10 z"})))),
      graph.edges.map((edge) => flowEdge(repo, edge, tip)), ghost);
    const canvas = h("div", {class: "flow-canvas", "data-repo": repo.path}, svg,
      graph.nodes.map((node) => flowNode(repo, node, branches.get(node.name))),
      graph.edges.filter((edge) => edge.result === "conflict").map((edge) => flowFiles(repo, edge)));
    canvas.style.width = `${graph.width}px`;
    canvas.style.height = `${graph.height}px`;
    flowDrag(canvas, repo, ghost);
    return h("section", {class: "art-group flow-group", "data-repo": repo.path, "aria-label": repo.name},
      h("div", {class: "art-group-label"}, icon("bi-git"), h("span", {title: repo.name}, repo.name), counter(edges.length)),
      h("div", {class: "flow-scroll"}, canvas));
  }

  /**
   * @param {Array<object>} repos the repositories of the tree.
   * @returns {object|null} the repository the Add edge form names: the one picked there, else the first with an edge,
   * else the first.
   */
  function flowFocus(repos) {
    const edges = tree.flows.edges;
    return repos.find((repo) => repo.path === flowView.repo) || repos.find((repo) => edges.some((edge) => edge.repo === repo.path)) || repos[0] || null;
  }

  /**
   * @param {Array<object>} repos the repositories of the tree.
   * @param {object|null} focus flowFocus().
   * @returns {HTMLElement} the Add edge form, the keyboard and narrow-screen way to what a drag does.
   */
  function flowForm(repos, focus) {
    const names = focus ? focus.branches.map((entry) => entry.name) : [];
    const pick = (key, label) => h("select", {class: "field", name: key, "aria-label": label, title: label, on: {change: (event) => {
      flowView[key] = event.target.value;
    }}}, h("option", {value: ""}, `${label} …`), names.map((name) => h("option", {value: name, selected: flowView[key] === name}, name)));
    const repoPick = h("select", {class: "field", name: "repo", "aria-label": "Repository", title: "Repository", on: {change: (event) => {
      Object.assign(flowView, {repo: event.target.value, from: "", to: ""});
      drawArtifacts();
    }}}, repos.map((repo) => h("option", {value: repo.path, selected: focus && repo.path === focus.path}, repo.name)));
    const from = pick("from", "From");
    const to = pick("to", "To");
    const add = h("button", {type: "submit", class: "btn small icon-only", ...named("Add edge", "Add edge: From flows into To; the hub refuses an edge onto itself, a duplicate or a cycle before your passkey signs")}, icon("bi-plus-lg"));
    return h("form", {class: "flow-add", role: "group", "aria-label": "Add edge", on: {submit: (event) => {
      event.preventDefault();
      if (!focus || !from.value || !to.value) {
        toast("Add edge: not possible", ["Pick a repository, From and To first."], false);
        return;
      }
      changeFlow("add", focus.path, from.value, to.value);
    }}}, repoPick, from, h("span", {class: "flow-arrow", ...named("flows into")}, icon("bi-arrow-right")), to, add);
  }

  function flowLegend() {
    const key = (tone, label) => h("span", {class: "flow-key", "data-tone": tone}, label);
    return h("div", {class: "flow-legend"}, key("ok", "merged"), key("neutral", "waiting or up to date"), key("bad", "conflict"),
      h("span", {}, "Drag a branch onto another to add an edge; click an edge for Remove and Run now."));
  }

  /**
   * @param {function(...string): boolean} hit the filter test of treeCards().
   * @param {boolean} glance as treeCards() takes it: without the Add edge form.
   * @param {Set<string>|null} only as treeCards() takes it; with one, only the flow edges it keeps and their branches.
   * @returns {count, nodes}: the Flow type (218): one card with the Add edge form and, per repository with an edge (and
   * the form's repository with all its branches), the left-to-right layered graph; count the edges shown.
   */
  function flowCards(hit, glance, only) {
    if (!tree.flows || tree.flows.error) {
      return {count: 0, nodes: [emptyState(tree.flows ? "No flows" : "Reading flows …", tree.flows ? tree.flows.error : "/api/flows answers in a moment.")]};
    }
    const repos = tree.data.repos;
    const focus = flowFocus(repos);
    const edges = tree.flows.edges.filter((edge) => !only || only.has(`flow:${edge.id}`));
    const known = new Map(repos.map((repo) => [repo.path, repo]));
    const lost = [...new Set(edges.map((edge) => edge.repo).filter((path) => !known.has(path)))].map((path) => ({name: path, path, branches: []}));
    const shown = [...repos, ...lost].map((repo) => {
      const mine = edges.filter((edge) => edge.repo === repo.path);
      const open = !only && focus && repo.path === focus.path;
      return {repo, mine, names: open ? repo.branches.map((entry) => entry.name) : [], show: (mine.length || open) && hit(repo.name, ...mine.flatMap((edge) => [edge.from, edge.to]), ...(open ? repo.branches.map((entry) => entry.name) : []))};
    }).filter((row) => row.show).sort((a, b) => (a.repo.name < b.repo.name ? -1 : a.repo.name > b.repo.name ? 1 : 0));
    const count = shown.reduce((sum, row) => sum + row.mine.length, 0);
    const groups = shown.length ? shown.map((row, index) => flowGroup(row.repo, row.mine, row.names, index)) : emptyState("Nothing found", "No flow edge matches the filter.");
    return {count, nodes: [h("div", {class: "card repo flat flow-card"}, h("div", {class: "flat-head"}, icon("bi-bezier2"), h("strong", {}, "Flow"), counter(count)),
      glance ? null : flowForm(repos, focus), flowLegend(), groups)]};
  }
