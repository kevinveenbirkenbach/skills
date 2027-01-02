  const NEW_INSTANCE = {name: "", url: ""};
  const UNTITLED = "Write a title first.";

  /**
   * @returns {Object[]} every OpenProject instance the laptop read, the default one first, each with its name.
   */
  const opInstances = () => (opView.data && opView.data.url ? [{...opView.data, name: CircleBoards.DEFAULT}, ...opView.data.further] : []);

  /**
   * @param {Object} row a board row.
   * @param {string} source its source.
   * @returns {string} what the card of a work package or version says instead of its source while there are several
   * instances: OP and its own, short enough for the card; "" else.
   */
  function instanceWord(row, source) {
    const many = Boolean(opView.data) && opView.data.further.length > 0;
    return many && ["openproject", "gantt"].includes(source) ? `OP · ${row.instance || CircleBoards.DEFAULT}` : "";
  }

  /**
   * @param {Object} place {instance, project}.
   * @returns {string} its name, with the instance once there are several.
   */
  function placeWords(place) {
    const held = opInstances();
    const on = held.find((one) => one.name === place.instance);
    const project = on && on.discovered.projects.find((row) => row.id === place.project);
    return `${held.length > 1 || place.instance !== CircleBoards.DEFAULT ? `${place.instance}: ` : ""}${project ? revealed(project.name) : `Project ${place.project}`}`;
  }

  /**
   * @param {boolean} ticked only the projects the laptop reads, the only ones it writes to.
   * @returns {string[][]} [value, words] of the projects of every instance, the value as the settings keep it.
   */
  function placeChoices(ticked) {
    return opInstances().flatMap((one) => one.discovered.projects.filter((row) => !ticked || one.host.projects.includes(row.id)).map((row) => {
      const place = {instance: one.name, project: row.id};
      return [String(CircleBoards.valueOf(place)), placeWords(place)];
    }));
  }

  /**
   * @param {Object} node the person the task is for.
   * @param {string} circle the circle it is raised in, "" for none.
   * @param {string} own the project picked for this task alone, "" for none.
   * @returns {Object} {problem} that keeps the task from being made, else {place, user, words}: where it goes, the user
   * it is assigned to there, null for nobody, and both as a sentence.
   */
  function taskTarget(node, circle, own) {
    const {circles} = circlesPage.view;
    const found = CircleBoards.targetOf(circles, settings.task_boards.boards, circle, own);
    if (found.refused) {
      return {problem: found.refused};
    }
    const {place, from} = found;
    if (!placeChoices(true).some(([value]) => value === String(CircleBoards.valueOf(place)))) {
      return {problem: `The laptop does not read ${placeWords(place)}, so it writes nothing there. Tick it in the OpenProject menu of the board.`};
    }
    const user = CircleBoards.userOn(node.person.identities, place.instance);
    const why = from ? `, the project of the circle ${circles.find((row) => row.id === from).name}` : "";
    return {place, user, words: `Goes to ${placeWords(place)}${why}. ${user === null ? `${node.label} has no user there, so nobody is assigned.` : `Assigned to ${node.label}.`}`};
  }

  /**
   * @param {Object|null} channel {name, circles, words} of the channel message the task comes from, null for the page.
   * @param {Function} done runs once the task is signed.
   * @returns {HTMLElement} the form of a task for a person (375): it says where the task goes before the passkey is asked.
   */
  function personTaskForm(channel, done) {
    const option = ([value, words]) => h("option", {value}, words);
    const pick = (name, label, rows) => h("select", {class: "field", name, "aria-label": label}, rows.map(option));
    const circle = channel ? null : pick("circle", "Circle the task is raised in", circlesPage.view.circles.map((row) => [row.id, row.name]));
    const person = pick("person", "Person the task is for", humanPeople().map((node) => [node.person.id, node.label]));
    const own = pick("own", "Project of this task", [["", "Project of the circle"], ...placeChoices(true)]);
    const title = h("input", {class: "field", name: "title", placeholder: "Title", "aria-label": "Title", "data-history": "source-field"});
    const text = h("textarea", {class: "field", name: "text", rows: 3, placeholder: "Text", "aria-label": "Text", "data-history": "source-body"}, channel ? channel.words : "");
    const line = h("p", {role: "status", "data-task-target": ""});
    const make = h("button", {type: "submit", class: "btn small accept", "data-tip": "Makes the work package, with your passkey"}, icon("bi-key"), "Make the task");
    const target = () => {
      const node = humanPeople().find((one) => one.person.id === person.value);
      const raised = circle ? circle.value : CircleBoards.narrowest(CircleBoards.mirroring(circlesPage.view.circles, channelsPage.view.sources), channel.circles, person.value);
      return taskTarget(node, raised, own.value);
    };
    const told = () => {
      const found = target();
      line.textContent = found.problem || found.words;
      line.classList.toggle("task-problem", Boolean(found.problem));
      make.disabled = Boolean(found.problem);
    };
    const save = async (event) => {
      event.preventDefault();
      const found = target();
      if (found.problem || !title.value.trim()) {
        toast("No task was made", [found.problem || UNTITLED], false);
        return;
      }
      const {instance, project} = found.place;
      const at = instance === CircleBoards.DEFAULT ? {project} : {project, instance};
      if (await signSrc(SourceEdit.createItem("openproject", at, {subject: title.value.trim(), description: text.value, assignee: found.user}))) {
        done();
      }
    };
    const form = h("form", {class: "stack person-task", "aria-label": "Task for a person", on: {submit: save, change: told}}, channel ? h("p", {class: "muted"}, `From a message to the channel ${channel.name}.`) : h("label", {}, h("span", {}, "Raised in"), circle),
      h("label", {}, h("span", {}, "For"), person), h("label", {}, h("span", {}, "Goes to"), own), title, text, line, h("div", {class: "actions"}, make));
    told();
    return form;
  }

  const canTask = () => humanPeople().length > 0 && circlesPage.view !== null && circlesPage.view.circles.length > 0;

  /**
   * @returns {HTMLElement|null} the page of Controls › Circles that makes a task for a person, null before OpenProject, a
   * circle and a person are there.
   */
  function personTaskCard() {
    needBoardProjects();
    return canTask() && opInstances().length ? h("section", {class: "card stack", "aria-label": "Task for a person"}, h("h2", {}, "Task for a person"), personTaskForm(null, drawCircles)) : null;
  }

  /**
   * @param {Object} thread the open thread of a channel message.
   * @returns {HTMLElement|null} the button that makes a task for a person out of it, null without its channel.
   */
  function threadTask(thread) {
    const channel = channelRows().find((row) => row.id === thread.channel);
    const open = async () => {
      await needBoardProjects();
      if (!canTask() || !opInstances().length) {
        toast("No task was made", ["It needs a person, a circle and an OpenProject the laptop reads."], false);
        return;
      }
      openSheet("Task for a person", personTaskForm({name: channel.name, circles: channel.circles, words: thread.words}, closeSheet));
    };
    return channel ? h("div", {class: "actions"}, h("button", {type: "button", class: "btn small ghost", "data-thread-task": thread.id, "data-tip": "Opens a form for a work package with this text", on: {click: open}}, icon("bi-person-check"), "Task for a person")) : null;
  }

  /**
   * @param {Object} one a further instance as /api/openproject serves it.
   * @returns {HTMLElement} its name and address, what the last run read there, and its ticks with the operator row.
   */
  function instanceRow(one) {
    const read = one.error ? pill(revealed(one.error), "bad") : pill(`${one.work_packages.length} items`, "ok");
    return h("details", {"data-op-instance": one.name}, h("summary", {}, `${one.name}: ${one.url ? revealed(one.url) : "no address"} `, read), discoveryList(one.host, one, one.name));
  }

  /**
   * @returns {HTMLElement|null} the page of Controls › Circles with the further OpenProject instances and the two rows
   * that add one, null before the default one is there. The laptop alone keeps the list.
   */
  function instancesCard() {
    const data = opView.data;
    if (!data || !data.url) {
      return null;
    }
    const form = {...NEW_INSTANCE};
    const rows = h("div", {class: "stack-tight", "aria-live": "polite"});
    const told = () => {
      const fits = CircleBoards.nameFits(form.name) && !data.further.some((one) => one.name === form.name) && CircleBoards.urlFits(form.url);
      const commands = fits ? [OpenProjectInbox.pickCommand(data.host, form.url, {projects: new Set(), boards: new Set()}, form.name), data.host.store.replace(data.url, form.url)] : [];
      rows.replaceChildren(...commands.map((command) => h("div", {class: "op-command"}, commandChip(command), copyButton(command))));
    };
    const field = (key, label) => h("input", {class: "field", type: "text", placeholder: label, "aria-label": label, "data-no-history": "typed once", on: {input: (event) => {
      form[key] = event.target.value.trim().replace(/\/+$/, "");
      told();
    }}});
    return h("section", {class: "card stack op-instances", "aria-label": "OpenProject instances"}, h("h2", {}, "OpenProject instances"), h("p", {class: "muted"}, `The hub works with ${revealed(data.url)}. Tasks for a person can go to further ones, such as that of a shared flat or a business.`),
      data.further.map(instanceRow), h("p", {class: "muted"}, "One more: give it a name of small letters and its address, then run both rows on the laptop."), field("name", "Name of the further instance"), field("url", "Its address, https://"), rows);
  }
