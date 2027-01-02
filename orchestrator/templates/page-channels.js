  const channelsPage = {view: null, problem: "", asked: false, parts: null, edit: "", thread: null};
  const NEW_CHANNEL = "new";
  const SOURCE_KINDS = [["matrix", "Matrix room"], ["openproject", "Group in OpenProject"]];
  const THREAD_BYTES = 16;

  async function fetchChannels() {
    channelsPage.asked = true;
    const found = await getJson("/api/channels");
    Object.assign(channelsPage, found.ok && found.data ? {view: found.data, problem: ""} : {problem: fail(found)[0]});
    drawChannels();
    drawSpeak();
  }

  const channelRows = () => (channelsPage.view ? channelsPage.view.channels : []);

  /**
   * @returns {string[][]} [value, label] of every channel, for the composer; the first call reads them from the hub.
   */
  function channelRecipients() {
    if (!channelsPage.asked) {
      channelsPage.asked = true;
      window.setTimeout(fetchChannels, 0);
    }
    return ChannelWays.recipients(channelRows());
  }

  /**
   * @param {string} key the recipient picked in the composer.
   * @returns {string} what the composer says about it: whom a channel reaches, else matrixNote().
   */
  function recipientNote(key) {
    const channel = ChannelWays.isChannel(key) ? channelRows().find((row) => row.id === ChannelWays.idOf(key)) : null;
    return channel ? ChannelWays.note(channel) : matrixNote(key);
  }

  /**
   * @param {Object} message {to, cls, text, voice, upload} of the composer, to the channel as it names it.
   * @returns {Promise<boolean>} whether the hub took it: one passkey for the message of everyone the page showed.
   */
  async function channelSend({to: key, cls, text: typed, voice, upload}) {
    const text = SignItems.pyStrip(typed);
    const channel = channelRows().find((row) => row.id === ChannelWays.idOf(key));
    const label = `Message to the channel ${channel ? channel.name : key}`;
    if (!channel) {
      toast(`${label}: not sent`, ["No such channel"], false);
      return false;
    }
    const why = ChannelWays.refusal({voice, upload});
    if (why) {
      toast(`${label}: not sent`, [why], false);
      return false;
    }
    const thread = ChannelWays.threadId(window.crypto.getRandomValues(new Uint8Array(THREAD_BYTES)));
    const fields = {channel: channel.id, class: cls, text, thread};
    const items = ChannelWays.messages(channel, {cls, text, thread}, SignItems.items);
    if (!items.length) {
      toast(`${label}: not sent`, [ChannelWays.note(channel)], false);
      return false;
    }
    const signed = await signedProof("/api/channels/message/sign", fields, `${label}. ${ChannelWays.toSign(channel)}`, undefined, items);
    if (!signed) {
      return false;
    }
    const result = await sendJson("/api/channels/message", {...fields, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return false;
    }
    const {state: went, lines} = ChannelWays.handed(channel, result.data);
    toast(`${label}: ${went}`, lines, result.data.ok);
    await fetchChannels();
    return true;
  }

  /**
   * @param {Object[]} items channels and mappings to set or drop.
   * @param {string} label what the passkey prompt and the notice say.
   */
  async function signChannels(items, label) {
    const signed = await signedProof("/api/channels/sign", {items}, label, undefined, items);
    if (!signed) {
      return;
    }
    const result = await sendJson("/api/channels", {items, proof: signed.proof});
    toast(result.ok ? label : `${label}: not changed`, result.ok ? [] : fail(result), result.ok);
    if (result.ok) {
      channelsPage.edit = "";
    }
    await fetchChannels();
  }

  const tickBox = (name, value, label, checked) => h("label", {class: "row"}, h("input", {type: "checkbox", name, value, checked: checked ? true : null}), ` ${label}`);
  const tickedOf = (form, name) => [...form.querySelectorAll(`input[name="${name}"]:checked`)].map((box) => box.value);

  /**
   * @param {Object|null} channel the channel the form changes, null for a new one.
   * @returns {HTMLElement} its name, the circles it reaches and the ways it goes out on.
   */
  function channelForm(channel) {
    const {circles} = channelsPage.view;
    const title = channel ? `Change the channel ${channel.name}` : "A new channel";
    const name = h("input", {class: "field", name: "name", value: channel ? channel.name : "", placeholder: "Name of the channel", "aria-label": "Name of the channel", "data-no-history": "one name typed once"});
    const problem = h("p", {class: "muted", role: "status"});
    const save = (event) => {
      event.preventDefault();
      const id = channel ? channel.id : Circles.slug(name.value);
      const [into, ways] = [tickedOf(form, "circle"), tickedOf(form, "way")];
      if (!id || !into.length || !ways.length) {
        problem.textContent = "A channel needs a name, a circle and a way to send.";
        return;
      }
      if (!channel && channelRows().some((row) => row.id === id)) {
        problem.textContent = "There is a channel of that name.";
        return;
      }
      signChannels([SignItems.items.channel("set", id, name.value.trim(), into, ways)], `${channel ? "Change" : "Make"} the channel ${name.value.trim()}`);
    };
    const form = h("form", {class: "stack channel-form", "data-channel-form": channel ? channel.id : "", "aria-label": title, on: {submit: save}}, h("h4", {}, title), name,
      h("fieldset", {}, h("legend", {}, "Reaches"), circles.length ? circles.map((circle) => tickBox("circle", circle.id, circle.name, channel && channel.circles.includes(circle.id))) : "Make a circle first."),
      h("fieldset", {}, h("legend", {}, "Goes out by"), ChannelWays.WAYS.map(([way, label]) => tickBox("way", way, label, channel && channel.transports.includes(way)))),
      problem, h("div", {class: "actions"}, h("button", {type: "submit", class: "btn small accept", "data-tip": "Keeps this channel, with your passkey"}, icon("bi-key"), channel ? "Save" : "Make")));
    return form;
  }

  /**
   * @param {string} id the channel whose form opens, NEW_CHANNEL for a new one; the open one closes.
   */
  function editChannel(id) {
    channelsPage.edit = channelsPage.edit === id ? "" : id;
    drawChannels();
    channelsPage.parts[0].querySelector(channelsPage.edit ? '.channel-form input[name="name"]' : `[data-change="${CSS.escape(id)}"]`).focus();
  }

  function channelCard(channel) {
    const waiting = channel.transports.filter((way) => channelsPage.view.ready[way]);
    const {some, none} = ChannelWays.sides(channel);
    return h("article", {class: "stack-tight", "data-channel": channel.id, "aria-label": channel.name}, h("h3", {}, channel.name, " ", channel.transports.map((way) => [pill(ChannelWays.wayOf(way), "neutral"), " "])),
      waiting.map((way) => h("p", {class: "muted", "data-not-ready": way}, `${ChannelWays.wayOf(way)}: ${channelsPage.view.ready[way]}`)), h("p", {"data-reaches": String(some.length)}, some.length ? `Reaches ${some.join(", ")}.` : "Reaches nobody."), none.length ? h("p", {class: "muted", "data-misses": String(none.length)}, `No address for ${none.join(", ")}.`) : null,
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small ghost", "aria-expanded": String(channelsPage.edit === channel.id), "data-change": channel.id, on: {click: () => editChannel(channel.id)}}, "Change"),
        h("button", {type: "button", class: "btn small ghost", "data-end": channel.id, "data-tip": "Ends this channel, with your passkey", on: {click: () => signChannels([SignItems.items.channel("drop", channel.id, channel.name, [], [])], `End the channel ${channel.name}`)}}, "End this channel")),
      channelsPage.edit === channel.id ? channelForm(channel) : null);
  }

  function sourceRow(source) {
    const {circles, groups} = channelsPage.view;
    const circle = circles.find((row) => row.id === source.circle);
    const group = groups.find((row) => row.id === source.target);
    const where = source.source === "matrix" ? `the Matrix room ${source.target}` : `the group ${group ? group.name : source.target} in OpenProject`;
    const nobody = source.problem ? [] : [h("li", {class: "muted"}, "Nobody yet: the laptop reads it every few minutes.")];
    const members = source.members.length ? source.members.map((row) => h("li", {"data-mirrored": row.member}, revealed(row.name), " ", row.person ? null : pill("unmapped", "warn"))) : nobody;
    return h("article", {class: "stack", "data-mirror": source.circle}, h("p", {}, `${circle ? circle.name : source.circle} mirrors ${where}.`), source.problem ? h("p", {"data-mirror-problem": source.circle}, pill("not read", "bad"), ` ${source.problem}.`) : null, h("ul", {class: "circle-members", "aria-label": `Who is in ${where}`}, members),
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small ghost", "data-unmirror": source.circle, "data-tip": "The circle keeps its own members; with your passkey", on: {click: () => signChannels([SignItems.items.circleSource(source.circle, "", "")], `${circle ? circle.name : source.circle} mirrors nothing any more`)}}, "Stop mirroring")));
  }

  function sourceForm() {
    const {circles, groups} = channelsPage.view;
    const circle = h("select", {class: "field", name: "circle", "aria-label": "Circle that mirrors a group"}, circles.map((row) => h("option", {value: row.id}, row.name)));
    const kind = h("select", {class: "field", name: "source", "aria-label": "What it mirrors"}, SOURCE_KINDS.map(([value, label]) => h("option", {value}, label)));
    const room = h("input", {class: "field", name: "room", placeholder: "!room:server", "aria-label": "Id of the Matrix room", "data-no-history": "an id typed once"});
    const group = h("select", {class: "field", name: "group", "aria-label": "Group in OpenProject", hidden: true}, groups.length ? groups.map((row) => h("option", {value: row.id}, row.name)) : h("option", {value: ""}, "OpenProject shows no group"));
    kind.addEventListener("change", () => {
      room.hidden = kind.value !== "matrix";
      group.hidden = kind.value === "matrix";
    });
    const save = (event) => {
      event.preventDefault();
      const target = kind.value === "matrix" ? room.value.trim() : group.value;
      if (!target) {
        toast("Nothing is mirrored yet", [kind.value === "matrix" ? "Write the id of the Matrix room, such as !room:server." : "OpenProject shows no group: make one there, the laptop reads it every few minutes."], false);
        return;
      }
      signChannels([SignItems.items.circleSource(circle.value, kind.value, target)], `${circle.selectedOptions[0].textContent} mirrors ${kind.value === "matrix" ? target : group.selectedOptions[0].textContent}`);
    };
    return h("form", {class: "circle-join", "data-mirror-form": "", on: {submit: save}}, circle, kind, room, group, h("button", {type: "submit", class: "btn small accept", "data-tip": "Who is in the group counts as a member of the circle for channels; with your passkey"}, icon("bi-key"), "Mirror"));
  }

  function channelsBlock() {
    const turn = () => editChannel(NEW_CHANNEL);
    const open = channelsPage.edit === NEW_CHANNEL;
    const list = h("div", {class: "stack"});
    const pages = pagedInto("channels", list, channelRows().map(channelCard));
    return [h("p", {class: "muted"}, "A channel reaches everyone in its circles, each once per way. You write to it on the radio."), list, pages,
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn small icon-only", ...named("New channel", "Opens the form for a new channel"), "aria-expanded": String(open), "data-change": NEW_CHANNEL, on: {click: turn}}, icon("bi-plus-lg"))), open ? channelForm(null) : null];
  }

  function sourcesBlock() {
    const {sources, circles} = channelsPage.view;
    return [h("p", {class: "muted"}, "A circle can follow a group somewhere else. The hub reads who is in it and never changes it there."), sources.map(sourceRow), circles.length ? sourceForm() : h("p", {class: "muted"}, "Make a circle first.")];
  }

  const CHANNEL_PARTS = [["Channels", channelsBlock], ["Mirrored groups", sourcesBlock], ["Messages and answers", threadsBlock]];

  function drawChannels() {
    const {parts, problem, view} = channelsPage;
    for (const [at, [title, block]] of (parts ? CHANNEL_PARTS : []).entries()) {
      parts[at].replaceChildren(...[h("h2", {}, title), problem ? h("p", {class: "pill", "data-tone": "bad", role: "alert"}, problem) : null, ...(view ? block() : [])].flat().filter(Boolean));
    }
  }

  /**
   * @returns {HTMLElement[]} the channels, the mirrored groups and the threads of Controls › Circles (373, 374), each a
   * part of its own.
   */
  function channelSections() {
    if (!channelsPage.parts) {
      channelsPage.parts = CHANNEL_PARTS.map(([title]) => h("section", {class: "card stack channels", "aria-label": title}));
    }
    drawChannels();
    return channelsPage.parts;
  }
