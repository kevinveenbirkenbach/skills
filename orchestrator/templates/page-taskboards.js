  const TASK_RIGHTS = [["ask", "Ask me"], ["allow", "Allow"], ["never", "Never"]];
  const TASK_SIZES = [1, 2, 3, 5, 8, 13, 21];
  const ANY_AGENT = "*";
  const KEPT_BOARDS = "The next run of the laptop, at most five minutes away, follows it.";

  /**
   * @returns {Promise<void>} once the projects of OpenProject stand in the pickers.
   */
  async function needBoardProjects() {
    if (!opView.at && !opView.busy) {
      await fetchOpenproject();
      drawCircles();
    }
  }

  /**
   * @param {Object} change the fields of the task boards setting that become others.
   * @param {string} words what happened, for the toast.
   */
  async function saveTaskBoards(change, words) {
    if (await saveSettings({...settings, task_boards: {...settings.task_boards, ...change}})) {
      toast(words, [KEPT_BOARDS], true);
    }
    drawCircles();
  }

  /**
   * @param {string} name the key of the picker, its data-task-board.
   * @param {string} label what it asks for.
   * @param {Array[]} choices [value, words] of each choice.
   * @param {string} value the one that counts now.
   * @param {Function} change takes the picked value.
   * @returns {HTMLElement} the picker.
   */
  function boardPicker(name, label, choices, value, change) {
    const options = choices.map(([id, words]) => h("option", {value: String(id), selected: String(id) === value}, words));
    return h("select", {class: "field", "data-task-board": name, ...named(label, label), on: {change: (event) => change(event.target.value)}}, options);
  }

  /**
   * @returns {Array[]} [id, name] of each project OpenProject names here.
   */
  function boardProjects() {
    const found = opView.data ? opView.data.discovered : null;
    return found ? found.projects.map((row) => [row.id, revealed(row.name)]) : [];
  }

  /**
   * @param {string} saved the project a circle has as the settings keep it, "" without one.
   * @returns {string[][]} [value, words] of each project to pick, with the saved one also while OpenProject does not
   * name it, so it shows and can be taken away.
   */
  function projectChoices(saved) {
    const found = placeChoices(false);
    return saved === "" || found.some(([value]) => value === saved) ? found : [...found, [saved, placeWords(CircleBoards.placeOf(saved))]];
  }

  function projectName(id) {
    const found = boardProjects().find(([project]) => project === id);
    return found ? found[1] : `Project ${id}`;
  }

  /**
   * @returns {HTMLElement} a project for each circle, on any instance (375); a circle without one takes the one of the circle around it.
   */
  function circleBoards() {
    const {circles} = circlesPage.view;
    if (!circles.length) {
      return h("p", {class: "muted"}, "There is no circle yet; make one on this page first.");
    }
    const {boards} = settings.task_boards;
    const pick = (circle) => (value) => {
      const others = Object.fromEntries(Object.entries(boards).filter(([id]) => id !== circle.id));
      const place = CircleBoards.placeOf(value);
      return saveTaskBoards({boards: value ? {...others, [circle.id]: CircleBoards.valueOf(place)} : others}, `${revealed(circle.name)}: ${value ? placeWords(place) : "no project"}`);
    };
    const savedOf = (circle) => (Object.hasOwn(boards, circle.id) ? String(boards[circle.id]) : "");
    return h("div", {class: "task-boards-list"}, circles.map((circle) => h("label", {class: "task-board"}, h("span", {}, revealed(circle.name)),
      boardPicker(`circle:${circle.id}`, `Project of the circle ${revealed(circle.name)}`, [["", "No project"], ...projectChoices(savedOf(circle))], savedOf(circle), pick(circle)))));
  }

  /**
   * @param {Object} line a line {agent, project, create, change} of the rules.
   * @param {number} at its place in them.
   * @returns {HTMLElement} its row.
   */
  function boardRule(line, at) {
    const {rights} = settings.task_boards;
    const who = line.agent === ANY_AGENT ? "All agents" : revealed(line.agent);
    const label = `${who} in ${projectName(line.project)}`;
    const right = (act, word) => h("td", {}, boardPicker(`${act}:${at}`, `${word} packages: ${label}`, TASK_RIGHTS, line[act],
      (value) => saveTaskBoards({rights: rights.map((one, index) => (index === at ? {...one, [act]: value} : one))}, `${label}: ${word.toLowerCase()} is ${value}`)));
    const drop = h("button", {type: "button", class: "btn small icon-only", ...named(`Remove the line: ${label}`, `Remove the line: ${label}. You are asked again.`),
      on: {click: () => saveTaskBoards({rights: rights.filter((_, index) => index !== at)}, `${label}: you are asked again`)}}, icon("bi-x-lg"));
    return h("tr", {"data-task-rule": `${line.agent}:${line.project}`}, h("th", {scope: "row"}, who), h("td", {}, projectName(line.project)), right("create", "New"), right("change", "Change"), h("td", {}, drop));
  }

  /**
   * @returns {HTMLElement} the rules with a form for one more line. A project on no line asks by a card.
   */
  function boardRules() {
    const {rights} = settings.task_boards;
    const picked = {agent: ANY_AGENT, project: ""};
    const add = () => {
      const project = Number(picked.project);
      if (!project || rights.some((line) => line.agent === picked.agent && line.project === project)) {
        toast("Nothing was added", [project ? "There is a line for it already." : "Pick a project first."], false);
        return null;
      }
      return saveTaskBoards({rights: [...rights, {agent: picked.agent, project, create: "ask", change: "ask"}]}, `One more line for ${projectName(project)}`);
    };
    const table = rights.length ? h("div", {class: "matrix-scroll"}, h("table", {class: "matrix task-rules", "aria-label": "Who may write into which project"},
      h("thead", {}, h("tr", {}, ["Agent", "Project", "New", "Change", ""].map((word) => h("th", {scope: "col"}, word)))), h("tbody", {}, rights.map(boardRule)))) : null;
    return h("div", {class: "task-boards-list"}, table, h("p", {class: "muted"}, "A project without a line asks you by a card. The line of an agent wins over the one for all."), h("div", {class: "actions"},
      boardPicker("rule-agent", "Agent of the new line", [[ANY_AGENT, "All agents"], ...state.agent_order.map((name) => [name, revealed(name)])], picked.agent, (value) => { picked.agent = value; }),
      boardPicker("rule-project", "Project of the new line", [["", "Project …"], ...boardProjects()], picked.project, (value) => { picked.project = value; }),
      h("button", {type: "button", class: "btn small", "data-task-board": "rule-add", on: {click: add}}, "Add a line")));
  }

  /**
   * @returns {HTMLElement} the page of Controls › Circles for the large tasks of the agents (453): the project
   * of each circle, and, off by default, from which size a task is large and the rules.
   */
  function taskBoardsCard() {
    const {on, size} = settings.task_boards;
    const turn = (event) => saveTaskBoards({on: event.target.checked}, event.target.checked ? "Large tasks go to OpenProject" : "No task goes to OpenProject");
    const toggle = h("label", {class: "check"}, h("input", {type: "checkbox", checked: on, "data-task-board": "on", "data-tip": "Switches the copy of large tasks to OpenProject, with your passkey", on: {change: turn}}), "Large tasks of the agents stand in OpenProject");
    const sizes = h("label", {class: "task-board"}, h("span", {}, "Large from complexity"),
      boardPicker("size", "Large from complexity", TASK_SIZES.map((one) => [one, String(one)]), String(size), (value) => saveTaskBoards({size: Number(value)}, `Large from complexity ${value}`)));
    const {problem} = state.task_boards;
    const more = on ? [problem ? h("p", {class: "task-problem"}, revealed(problem)) : null, sizes, h("p", {class: "muted"}, "A requirement or a release always counts as large."), h("h4", {}, "Rules"), boardRules()] : [];
    needBoardProjects();
    return h("section", {class: "card stack-tight task-boards", "aria-label": "Tasks in OpenProject"}, h("h3", {}, "Tasks in OpenProject"), h("h4", {}, "Project of each circle"), circleBoards(), toggle, ...more);
  }

  /**
   * @param {Object} row a row of state.tasks.
   * @returns {HTMLElement|null} where its work package stands, what a person changed there, and why none was written.
   */
  function taskPackage(row) {
    const found = row.package;
    if (!found) {
      return null;
    }
    const link = found.url ? h("a", {class: "btn small", href: found.url, target: "_blank", rel: "noopener noreferrer", "data-package": String(found.id)}, icon("bi-kanban"), `Work package ${found.id}`) : null;
    const told = Object.entries(found.person).map(([name, value]) => `${name} ${value ? value : "none"}`);
    return h("div", {class: "task-package"}, link, told.length ? h("p", {class: "muted"}, `Changed there by a person: ${revealed(told.join(", "))}`) : null, found.reason ? h("p", {class: "task-problem"}, `OpenProject: ${revealed(found.reason)}`) : null);
  }

  /**
   * @returns {HTMLElement|null} how many open tasks of each agent miss a role or a key result, null without any.
   */
  function taskGapsLine() {
    const {gaps} = state.task_boards;
    if (!gaps.length) {
      return null;
    }
    const all = gaps.reduce((sum, one) => sum + one.tasks, 0);
    return h("details", {class: "task-gaps"}, h("summary", {"data-tip": "Shows how many each agent has"}, `${all} open ${all === 1 ? "task misses" : "tasks miss"} a role or a key result`),
      h("ul", {}, gaps.map((one) => h("li", {"data-gap-agent": one.agent}, `${revealed(one.agent)}: ${one.tasks}`))));
  }
