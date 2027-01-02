  const CIRCLE_KINDS = [["agents", "Agent"], ["people", "Person"], ["circles", "Circle"]];
  const circlesPage = {view: null, problem: "", picks: {}, dom: null};

  async function fetchCircles() {
    const found = await getJson("/api/circles");
    Object.assign(circlesPage, found.ok && found.data ? {view: found.data, problem: ""} : {problem: fail(found)[0]});
    drawCircles();
  }

  const signCircles = (changes, label) => signNoteChanges(changes, label, fetchCircles);

  function memberName(kind, member) {
    const {people, circles} = circlesPage.view;
    const known = kind === "people" ? people.find((row) => row.id === member) : kind === "circles" ? circles.find((row) => row.id === member) : null;
    return known ? known.name : member;
  }

  function circleMember(circle, kind, noun, member) {
    const name = memberName(kind, member);
    const out = () => signCircles([Circles.set(circle.id, Circles.moved(circle.members, kind, member, false))], `Take ${name} out of ${circle.name}`);
    return h("li", {"data-member": member, "data-kind": kind}, kind === "agents" ? null : h("span", {class: "muted"}, `${noun} `), name, " ",
      h("button", {type: "button", class: "btn small ghost", "aria-label": `Take ${name} out of ${circle.name}`, "data-out": member, on: {click: out}}, icon("bi-x-lg")));
  }

  /**
   * @param {Object} circle a row of /api/circles.
   * @returns {HTMLElement} the form that puts an agent, a person or another circle into it.
   */
  function joinForm(circle) {
    const {agents, people, circles} = circlesPage.view;
    const free = {agents: agents.map((name) => [name, name]), people: people.map((row) => [row.id, row.name]), circles: circles.filter((row) => row.id !== circle.id).map((row) => [row.id, row.name])};
    const options = CIRCLE_KINDS.flatMap(([kind, noun]) => free[kind].filter(([member]) => !circle.members[kind].includes(member)).map(([member, name]) => h("option", {value: `${kind} ${member}`}, kind === "agents" ? name : `${noun}: ${name}`)));
    const pick = h("select", {class: "field", name: "member", "aria-label": `Who joins ${circle.name}`}, h("option", {value: ""}, "Who joins"), options);
    const typed = h("input", {class: "field", name: "agent", placeholder: "or the name of an agent", "aria-label": `Name of an agent that joins ${circle.name}`, "data-no-history": "one name typed once"});
    return h("form", {class: "circle-join", "data-join": circle.id, on: {submit: (event) => {
      event.preventDefault();
      const [kind, member] = typed.value.trim() ? ["agents", typed.value.trim()] : [pick.value.split(" ")[0], pick.value.split(" ").slice(1).join(" ")];
      if (member) {
        signCircles([Circles.set(circle.id, Circles.moved(circle.members, kind, member, true))], `Put ${memberName(kind, member)} into ${circle.name}`);
      }
    }}}, pick, typed, h("button", {type: "submit", class: "btn small accept", "data-tip": "Puts them into this circle, with your passkey"}, icon("bi-key"), "Put in"));
  }

  function circleList(circle, title, rows, line) {
    if (!rows.length) {
      return null;
    }
    const list = h("ul", {});
    const pages = pagedInto(`circle:${circle.id}:${title}`, list, rows.map(line));
    return h("div", {class: "stack-tight"}, h("h4", {}, title), list, pages);
  }

  function circleCard(circle) {
    const drop = () => signCircles([["drop", circle.id]], `Remove the circle ${circle.name}`);
    return h("article", {class: "card stack", "data-circle": circle.id, "aria-label": circle.name},
      h("h3", {}, circle.name, " ", circle.waits ? pill("waits for the laptop", "warn") : null),
      h("ul", {class: "circle-members", "aria-label": `Members of ${circle.name}`}, CIRCLE_KINDS.flatMap(([kind, noun]) => circle.members[kind].map((member) => circleMember(circle, kind, noun, member)))),
      joinForm(circle),
      circleList(circle, "Who works on what", circle.tasks, (row) => h("li", {"data-task": row.task}, `${row.agent}: ${row.task}`, row.what ? h("span", {class: "muted"}, ` ${row.what}`) : null)),
      circleList(circle, "Newest lessons", circle.lessons, (row) => h("li", {"data-lesson": row.note}, row.name || row.note, row.what ? `: ${row.what}` : "", h("span", {class: "muted"}, ` ${row.author}, `), when(row.at))),
      circleList(circle, "Scripts", circle.scripts, (row) => h("li", {"data-script": row.script}, h("code", {}, row.script), ` ${row.purpose} `, h("span", {class: "muted"}, `of ${row.owner}`))),
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small ghost", "data-drop": circle.id, "data-tip": "Ends this circle, with your passkey", on: {click: drop}}, "Remove this circle")));
  }

  function circlesBlock() {
    const {leaving, first, handing} = circlesPage.view;
    const name = h("input", {class: "field", name: "name", placeholder: "Name of a new circle", "aria-label": "Name of a new circle", "data-no-history": "one name typed once"});
    const make = (event) => {
      event.preventDefault();
      const id = Circles.slug(name.value);
      if (id) {
        signCircles(Circles.made([{id, name: name.value.trim()}]), `Make the circle ${name.value.trim()}`);
      }
    };
    const turn = () => signCircles([["handing", handing ? "off" : "on"]], handing ? "Hand out no notes" : "Hand notes to agents");
    return h("section", {class: "stack", "aria-label": "Circles"}, h("div", {class: "card stack"}, h("h2", {}, "Circles"),
      h("p", {class: "muted"}, "Inside a circle agents share their notes at once. A circle is no lock: the notes are files every agent on the laptop can open."),
      first.length ? h("div", {class: "actions"}, h("button", {type: "button", class: "btn accept", "data-first": String(first.length), "data-tip": "Makes all of them at once, with your passkey", on: {click: () => signCircles(Circles.made(first), `Make the first ${first.length} circles`)}}, icon("bi-key"), `Make the first ${first.length}: ${first.map((row) => row.name).join(", ")}`)) : null,
      h("form", {class: "circle-join", "data-new": "", on: {submit: make}}, name, h("button", {type: "submit", class: "btn small accept", "data-tip": "Makes an empty circle, with your passkey"}, icon("bi-key"), "Make")),
      h("p", {"data-handing": String(handing)}, handing ? "Agents get up to five fitting notes when they open a file. " : "No agent is handed notes by itself. ", h("button", {type: "button", class: "btn small ghost", "data-turn": handing ? "off" : "on", "data-tip": "Decides for all agents, with your passkey", on: {click: turn}}, icon("bi-key"), handing ? "Switch it off" : "Switch it on"))),
    leaving.length ? h("p", {"data-leaving": String(leaving.length)}, `Still in force until the laptop takes the change: ${leaving.join(", ")} `, pill("waits for the laptop", "warn")) : null);
  }

  const climbLocked = (row) => row.held.length > 0 || Boolean(row.hidden) || row.released;

  /**
   * @param {Object} row a proposal of today's card.
   * @param {boolean} locked climbLocked() of it: whether it cannot be released, or is already.
   * @returns {Object} tick, the box that picks it, and target, the field for the one repository it is released to; both
   * keep what was put in for this text while the page is drawn again.
   */
  function climbFields(row, locked) {
    const text = row.commit + row.note;
    const untouched = {ticked: false, repository: Circles.repositoryOf(row.applies)};
    const picked = {...untouched, ...circlesPage.picks[text]};
    const keep = (change) => {
      circlesPage.picks[text] = {...picked, ...circlesPage.picks[text], ...change};
    };
    const disabled = locked ? true : null;
    const name = revealed(row.name || row.note);
    const tick = h("input", {type: "checkbox", "data-tick": row.note, "aria-label": `Release ${name}`, checked: picked.ticked && !locked ? true : null, disabled, on: {change: () => keep({ticked: tick.checked})}});
    const target = h("input", {class: "field", name: "repository", value: picked.repository, placeholder: "owner/name, empty for every agent", "aria-label": `Only for this repository: ${name}`, "data-no-history": "a repository typed once", disabled, on: {input: () => keep({repository: target.value.trim()})}});
    return {tick, target};
  }

  /**
   * @param {Object} row a proposal of today's card.
   * @returns {HTMLElement} its text, where it comes from, its evidence, what the leak check says, and for whom a tick
   * releases it; an agent wrote all of it, so revealed() marks every character that hides or reorders text.
   */
  function climbRow(row) {
    const locked = climbLocked(row);
    const {tick, target} = climbFields(row, locked);
    const name = revealed(row.name || row.note);
    const evidence = row.evidence ? `Evidence: ${revealed(row.evidence)}.` : "Evidence: none given.";
    return h("li", {class: "climb-row stack-tight", "data-climb": row.note}, h("label", {class: "row"}, tick, " ", h("strong", {}, name), row.released ? pill("released", "ok") : null),
      h("p", {}, `${revealed(row.why)}. Written by ${revealed(row.author)}, `, when(row.at), `. ${evidence}`),
      h("p", {"data-leaks": String(row.held.length)}, Circles.findings(row), row.hidden ? ` The ${row.hidden}.` : "", locked && !row.released ? " It cannot be released." : ""),
      row.withheld ? h("p", {class: "muted"}, `No text is shown: ${row.withheld}.`) : h("pre", {class: "note-changes", tabindex: "0", "aria-label": `Text of ${name}`}, revealedLines(row.text)), h("label", {}, "Only for this repository", target));
  }

  function climbBlock() {
    const {climb} = circlesPage.view;
    const open = climb.filter((row) => !climbLocked(row));
    const list = h("ul", {class: "climb-list"});
    const pages = pagedInto("circles-climb", list, climb.map(climbRow));
    const send = () => {
      const ticked = open.filter((row) => (circlesPage.picks[row.commit + row.note] || {}).ticked);
      if (ticked.length) {
        signNoteChanges(ticked.map((row) => Circles.release(row, circlesPage.picks[row.commit + row.note].repository)), `Release ${ticked.length} note${ticked.length === 1 ? "" : "s"}`, (taken) => {
          circlesPage.picks = taken ? {} : circlesPage.picks;
          fetchCircles();
        });
      }
    };
    return h("section", {class: "card stack", "aria-label": "Notes that could climb"}, h("h2", {}, "Notes that could climb"),
      climb.length
        ? h("div", {class: "stack"}, h("p", {class: "muted"}, "One card a day. A tick releases exactly this text, on the laptop and in the cloud. Without a tick it stays where it is."), list, pages,
          open.length ? h("div", {class: "actions"}, h("button", {type: "button", class: "btn accept", "data-release": "", "data-tip": "Releases exactly the texts you ticked, with your passkey", on: {click: send}}, icon("bi-key"), "Release the ticked ones")) : null)
        : h("p", {class: "muted", "data-no-climb": ""}, "Nothing today. A note comes here when agents of two circles used it, or two agents wrote down the same."));
  }

  function releasedBlock() {
    const list = h("ul", {});
    const pages = pagedInto("circles-released", list, circlesPage.view.released.map((row) => h("li", {"data-released": row.note}, `${row.note}: ${row.level === "all" ? "every agent" : row.repository} `, row.changed ? pill("the note changed since; the released text stays as it was", "warn") : null, " ",
        h("button", {type: "button", class: "btn small ghost", "data-recall": row.note, "data-tip": "Ends the release of this note, with your passkey", on: {click: () => signCircles([["recall", row.note]], `Take back ${row.note}`)}}, icon("bi-arrow-counterclockwise"), "Take back"))));
    return h("section", {class: "card stack", "aria-label": "Released"}, h("h2", {}, "Released"), list, pages);
  }

  function drawCircles() {
    if (!circlesPage.dom || !circlesPage.dom.isConnected) {
      return;
    }
    const problem = circlesPage.problem || (circlesPage.view && circlesPage.view.problem);
    const sections = () => [climbBlock(), circlesBlock(), ...(circlesPage.view.circles.length ? [circleOrderBlock()] : []), ...channelSections(), ...circlesPage.view.circles.map(circleCard), ...(circlesPage.view.released.length ? [releasedBlock()] : []), taskBoardsCard(), instancesCard(), personTaskCard()].filter(Boolean);
    circlesPage.dom.replaceChildren(...[problem ? h("p", {class: "pill", "data-tone": "bad", role: "alert"}, problem) : null, circlesPage.view && sectionPages("rules/circles", sections())].filter(Boolean));
  }

  /**
   * @returns {HTMLElement} Controls › Circles (451): the notes that could climb with their release, the switch, one
   * page per circle with its members, tasks, lessons and scripts, and the tasks that go to OpenProject (453).
   */
  function circlesPanel() {
    circlesPage.dom = h("div", {class: "stack"});
    window.setTimeout(() => fetchChannels().then(fetchCircles), 0);
    return h("section", {class: "stack circles-panel", "aria-label": "Circles"}, circlesPage.dom);
  }
