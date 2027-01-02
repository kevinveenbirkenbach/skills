  async function openThread(id) {
    const found = channelsPage.thread && channelsPage.thread.id === id ? null : await getJson(`/api/threads?id=${encodeURIComponent(id)}`);
    if (found && !found.ok) {
      toast("The thread did not open", fail(found), false);
      return;
    }
    channelsPage.thread = found && found.data;
    drawChannels();
    document.querySelector(`[data-thread-open="${CSS.escape(id)}"]`).focus();
  }

  /**
   * @param {Object} row a recipient of the thread.
   * @returns {HTMLElement} the four marks of it on its way, each with the time it was first seen.
   */
  function markList(row) {
    return h("dl", {class: "thread-marks"}, ChannelWays.MARKS.map(([mark, label]) => {
      const {known, at} = ChannelWays.marked(row, mark);
      return h("div", {"data-mark": mark, "data-state": !known ? "unknown" : at === null ? "open" : "seen"}, h("dt", {}, label), h("dd", {}, !known ? "unknown" : at === null ? "not yet" : when(at)));
    }));
  }

  /**
   * @param {Object} thread a thread of /api/threads.
   * @returns {HTMLElement} who got its message on which way with the marks, and the answers to it.
   */
  function threadView(thread) {
    const list = h("ul", {class: "thread-recipients", "aria-label": "Who got it"});
    const pages = pagedInto(`thread:${thread.id}`, list, thread.recipients.map((row) => h("li", {"data-recipient": row.name, "data-way": row.transport}, h("p", {}, row.name, " ", pill(ChannelWays.wayOf(row.transport), "neutral"), row.problem ? pill(row.problem, "bad") : null), markList(row))));
    const answers = h("ul", {class: "thread-answers", "aria-label": "Answers"});
    const more = pagedInto(`answers:${thread.id}`, answers, thread.replies.map((row) => h("li", {"data-answer-of": row.name}, h("p", {class: "muted"}, `${row.name}, ${ChannelWays.wayOf(row.transport)}, `, when(row.ts)), h("p", {}, revealed(row.words)), row.cut ? h("p", {class: "muted", "data-cut": row.id}, `The rest is in ${row.transport === "mail" ? "your mailbox" : "Matrix"}.`) : null)));
    return h("div", {class: "stack-tight thread-view", "data-thread": thread.id}, h("blockquote", {}, revealed(thread.words)), thread.recipients.length ? list : null, pages,
      h("h4", {}, "Answers"), thread.replies.length ? answers : h("p", {class: "muted"}, "No answer yet."), more, threadTask(thread));
  }

  function threadsBlock() {
    const {threads, older} = channelsPage.view;
    const open = channelsPage.thread;
    const list = h("ul", {class: "thread-list"});
    const shown = open ? threads.filter((row) => row.id === open.id) : threads;
    const pages = pagedInto("threads", list, shown.map((row) => h("li", {}, h("button", {type: "button", class: "btn small ghost", "data-thread-open": row.id, "aria-expanded": String(Boolean(open) && open.id === row.id), on: {click: () => openThread(row.id)}},
      when(row.ts), h("strong", {}, row.title), open ? null : h("span", {class: "thread-words"}, revealed(row.words))), open && open.id === row.id ? threadView(open) : null)));
    return [h("p", {class: "muted"}, "The hub keeps when each person got, read and answered a message, until you remove the person."), threads.length ? list : h("p", {class: "muted"}, "No message to a channel yet."), pages, older && !open ? h("p", {class: "muted", "data-older": ""}, `Only the newest ${threads.length} are listed.`) : null];
  }
