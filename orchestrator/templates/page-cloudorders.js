  const CLOUD_ORDERS_ROUTE = "/api/cloud/orders";
  const CLOUD_ORDERS_POLL = 2000;
  const CLOUD_ORDER_LIMIT = 60;
  const CLOUD_TEXT_LIMIT = 19000;
  const CLOUD_ORDER_WORDS = {say: "Message", handover: "Ask to hand over", stop: "Stop", go: "Let go on"};
  const CLOUD_FIXED_WORDS = {
    handover: "Please hand over now: put your state into your handover package as your brief says, then stop.",
    stop: "Stop now: put your work down and push nothing more. Wait for the message that lets you go on.",
    go: "Go on with your work.",
  };
  const CLOUD_THROUGH = ["done", "handed over", "wrong user"];
  const CLOUD_PAUSE = "https://claude.ai/code";
  const CLOUD_ORDER_OPEN = ["queued", "running"];
  const CLOUD_NOT_SENT = "not signed, nothing was sent";
  const cloudOrders = {orders: [], standing: null, stop: {state: "unknown", at: null, repositories: []}, at: 0, busy: false, timer: null, dom: null, waiting: new Map()};

  const cloudKey = (lane) => `${lane.repository}#${lane.pull.number}`;
  const cloudReached = () => (cloudBoard.data.lanes || []).filter((lane) => lane.pull && lane.repository && !["closed", "merged"].includes(lane.state));
  const cloudTextLong = (text) => [...text.replaceAll("<!--", "&lt;!--")].length > CLOUD_TEXT_LIMIT;
  const cloudOrderBusy = () => cloudOrders.orders.some((order) => CLOUD_ORDER_OPEN.includes(order.status));

  /**
   * @param {string} action say, handover, stop or go.
   * @param {Object[]} targets the lanes it goes to.
   * @param {string} text what they are told, "" for the words cloudorders.py sends in its place.
   * @returns {string} whom, where, what and how many, as the passkey prompt shows it.
   */
  function cloudOrderLabel(action, targets, text) {
    const whom = `${targets.length} cloud agent${targets.length === 1 ? "" : "s"}${targets.length ? `: ${targets.map((lane) => `${lane.topic} (${cloudKey(lane)})`).join(", ")}` : ""}`;
    const rules = {stop: " and close their branches on GitHub", go: " and open their branches on GitHub"}[action] || "";
    return `${CLOUD_ORDER_WORDS[action]}, ${whom}${rules}${targets.length ? `. Text: ${text.trim() ? text : CLOUD_FIXED_WORDS[action]}` : ""}`;
  }

  /**
   * @param {string} action say, handover, stop or go.
   * @param {Function} choose gives the lanes it goes to, asked again when the hub's list changed under a stop or go.
   * @param {string} text what they are told, "" for none.
   * @returns {Promise<{id: string, reason: string}>} the order the hub took, or id "" and why nothing was sent.
   */
  async function cloudOrder(action, choose, text) {
    const id = hexOf(crypto.getRandomValues(new Uint8Array(8)));
    for (const again of action === "stop" || action === "go" ? [true, false] : [false]) {
      const targets = choose();
      const item = SignItems.items.cloud(action, targets.map((lane) => ({repo: lane.repository, number: lane.pull.number, topic: lane.topic})), text, id);
      let refused = null;
      const signed = await proofFor([item], cloudOrderLabel(action, targets, text), (result) => {
        refused = result;
        return true;
      }, [item]);
      if (signed !== null) {
        const result = await sendJson(CLOUD_ORDERS_ROUTE, {item, proof: signed.proof});
        return result.ok ? {id, reason: ""} : {id: "", reason: cloudOrderRefusal(result)};
      }
      if (refused === null) {
        return {id: "", reason: CLOUD_NOT_SENT};
      }
      await fetchCloudAgents();
      if (refused.status !== 409 || !again) {
        return {id: "", reason: cloudOrderRefusal(refused)};
      }
    }
  }

  function cloudOrderRefusal(result) {
    const status = result.data && result.data.status;
    const words = {running: "the last one of this kind still runs", changed: "the list of cloud agents changed; look again and send", sent: "it was sent already"};
    return words[status] || fail(result)[0];
  }

  /**
   * @param {Object} order {keys, kind, text}: cloudKey() of whom it goes to, say or handover, and the words.
   * @returns {Promise<Object[]>} {key, ok, reason} per key, once GitHub took or refused each comment; before the
   * passkey signs nothing goes out.
   */
  async function cloudSend({keys, kind, text}) {
    const all = (ok, reason) => keys.map((key) => ({key, ok, reason}));
    if (cloudTextLong(text)) {
      return all(false, `the text is too long, at most ${CLOUD_TEXT_LIMIT} characters`);
    }
    const lanes = cloudReached().filter((lane) => keys.includes(cloudKey(lane)));
    if (lanes.length !== keys.length) {
      return all(false, "the list of cloud agents changed; look again and send");
    }
    const taken = await cloudOrder(kind, () => lanes, text);
    if (!taken.id) {
      return all(false, taken.reason);
    }
    const ended = await new Promise((resolve) => {
      cloudOrders.waiting.set(taken.id, resolve);
      fetchCloudOrders();
    });
    const rows = new Map(ended.rows.map((row) => [row.key, row]));
    return keys.map((key) => ({key, ok: Boolean(rows.get(key)) && rows.get(key).state === "sent", reason: rows.has(key) ? rows.get(key).reason : ended.words.join(" ")}));
  }

  /**
   * @param {boolean} on true stops every cloud agent of the list, false lets them go on.
   * @returns {Promise<{ok: boolean, reason: string}>} once the hub took the signed order, so the other button works at
   * once; how far it is stands in the live region.
   */
  async function cloudStop(on) {
    await fetchCloudAgents();
    const total = cloudReached().length;
    const taken = await cloudOrder(on ? "stop" : "go", () => cloudReached().slice(0, CLOUD_ORDER_LIMIT), "");
    if (!taken.id) {
      toast(`${CLOUD_ORDER_WORDS[on ? "stop" : "go"]}: not sent`, [taken.reason], false);
    } else if (total > CLOUD_ORDER_LIMIT) {
      toast(`${total - CLOUD_ORDER_LIMIT} cloud agents get no message`, [`One signature reaches ${CLOUD_ORDER_LIMIT}. The rule on GitHub holds for all.`], false);
    }
    fetchCloudOrders();
    return {ok: Boolean(taken.id), reason: taken.reason};
  }

  /**
   * @returns {Promise} settles once the orders and the stop are read anew; asks again every CLOUD_ORDERS_POLL while one
   * is under way, and hands an ended one to the cloudSend() that waits for it.
   */
  async function fetchCloudOrders() {
    if (cloudOrders.busy) {
      return;
    }
    cloudOrders.busy = true;
    cloudOrders.at = nowSeconds();
    clearTimeout(cloudOrders.timer);
    const result = await getJson(CLOUD_ORDERS_ROUTE);
    cloudOrders.busy = false;
    if (result.ok && result.data) {
      Object.assign(cloudOrders, {orders: result.data.orders, standing: result.data.standing, stop: result.data.stop});
      for (const order of cloudOrders.orders.filter((one) => !CLOUD_ORDER_OPEN.includes(one.status) && cloudOrders.waiting.has(one.id))) {
        cloudOrders.waiting.get(order.id)(order);
        cloudOrders.waiting.delete(order.id);
      }
    }
    if (cloudOrderBusy() || cloudOrders.waiting.size) {
      cloudOrders.timer = setTimeout(fetchCloudOrders, CLOUD_ORDERS_POLL);
    }
    paintCloudOrders();
  }

  /**
   * @param {Object} order an order of /api/cloud/orders.
   * @param {number} now the time now in epoch seconds.
   * @returns {string} how far it is, such as "Stop: 3 of 12 sent, 9 wait: GitHub does not answer, for 2 min".
   */
  function cloudOrderText(order, now) {
    const count = (state) => order.rows.filter((row) => row.state === state).length;
    const why = (state) => {
      const row = order.rows.find((one) => one.state === state && one.reason);
      return row ? row.reason : "";
    };
    const parts = [["wait", "waiting"], ["failed", "failed"]].filter(([, state]) => count(state)).map(([word, state]) => `${count(state)} ${word}${why(state) ? `: ${why(state)}` : ""}`);
    const open = CLOUD_ORDER_OPEN.includes(order.status);
    const switched = order.words.some((text) => /^GitHub (stop|go): done$/.test(text));
    const words = order.words.filter((text) => !switched || !text.startsWith("GitHub | ")).map((text) => text.replace("GitHub | ", ""));
    const sent = order.keys.length && order.status !== "refused" ? [`${count("sent")} of ${order.keys.length} sent`] : [];
    return `${CLOUD_ORDER_WORDS[order.action]}: ${[order.status === "queued" ? "waits for the runner of this host" : "", ...sent, ...parts, ...words, open ? `for ${CloudBoard.age(order.created, now)}` : ""].filter(Boolean).join(", ")}`;
  }

  /**
   * @param {HTMLElement} holder the live region: it gets one line per order under way, and the newest one that did not
   * reach everybody; a line that says the same stays, so a screen reader hears each news once.
   */
  function paintCloudOrderLines(holder) {
    const shown = cloudOrders.orders.filter((order, index) => CLOUD_ORDER_OPEN.includes(order.status) || (index === 0 && order.status !== "done"));
    const texts = shown.map((order) => cloudOrderText(order, nowSeconds()));
    if (holder.dataset.told !== texts.join("\n")) {
      holder.dataset.told = texts.join("\n");
      holder.replaceChildren(...shown.map((order, index) => h("p", {"data-order": order.id, "data-status": order.status}, icon(CLOUD_ORDER_OPEN.includes(order.status) ? "bi-hourglass-split" : "bi-exclamation-triangle"), " ", revealed(texts[index]))));
    }
  }

  /**
   * @param {number} now the time now in epoch seconds.
   * @returns {string[]} while a stop stands: since when and by which order, who has confirmed it in a status written
   * after it and who has not, and where GitHub keeps the branches closed; [] while none does.
   */
  function cloudStopText(now) {
    const {standing, stop} = cloudOrders;
    const stands = standing !== null && standing.action === "stop";
    if (!stands && !["on", "partly"].includes(stop.state)) {
      return [];
    }
    const open = stop.repositories.filter((one) => one.stop !== "on").map((one) => one.name);
    const total = stop.repositories.length;
    const rules = `GitHub keeps the branches of the agents closed in ${total - open.length} of ${total} ${total === 1 ? "repository" : "repositories"}${open.length ? `, not in ${open.join(", ")}` : ""}`;
    if (!stands) {
      return [`${rules}, though no stop of this hub stands`];
    }
    const looked = stop.at !== null && CloudBoard.epochOf(stop.at) >= Math.floor(standing.created);
    const fresh = cloudBoard.data.t >= standing.created;
    const stopped = (lane) => fresh && lane.status !== null && lane.status.state === "stopped";
    const running = (cloudBoard.data.lanes || []).filter((lane) => stopped(lane) || CloudBoard.runs(lane) || lane.state === "stopped");
    const names = (sure) => running.filter((lane) => stopped(lane) === sure).map((lane) => lane.topic);
    const [done, missing] = [names(true), names(false)];
    return [
      `All stop since ${absolute.format(stampOf(standing.created))}, for ${CloudBoard.age(standing.created, now)}, by order ${standing.id}`,
      `${done.length} of ${CloudBoard.count(running.length, "agent")} confirmed it${done.length ? `: ${done.join(", ")}` : ""}${missing.length ? `. Not yet: ${missing.join(", ")}` : ""}${fresh ? "" : ". The list is older than the stop; the next one comes within five minutes"}`,
      looked ? rules : "Nobody has looked at the branches on GitHub since the stop",
    ];
  }

  /**
   * @param {string} key cloudKey() of an agent.
   * @returns {string} what became of the operator's last message to it, "" without one.
   */
  function cloudSaid(key) {
    const lane = cloudReached().find((one) => cloudKey(one) === key);
    const heard = lane ? lane.messages.filter((one) => one.kind === "say" && one.from.startsWith(HUMAN)).at(-1) : undefined;
    const order = cloudOrders.orders.find((one) => one.action === "say" && one.keys.includes(key));
    if (!lane || (!heard && !order)) {
      return "";
    }
    if (heard && (!order || CloudBoard.epochOf(heard.at) >= Math.floor(order.created))) {
      return `Your last message to ${lane.topic}: ${CloudBoard.markOf(heard).words}`;
    }
    const row = order.rows.find((one) => one.key === key);
    const {state, reason} = row === undefined ? {state: order.status, reason: order.words.join(" ")} : row;
    const stands = {sent: "sent, not read yet", waiting: "waits for GitHub", queued: "waits for the runner of this host"};
    const words = state in stands ? stands[state] : `not sent${reason ? `: ${reason}` : ""}`;
    return `Your last message to ${lane.topic}: ${words}`;
  }

  /**
   * @returns {Object} {box, whom, told}: the fold with a message to one agent. What is typed there stays in this browser
   * until it is sent (sheetDraft()).
   */
  function cloudWrite() {
    const whom = h("select", {class: "field", "aria-label": "Cloud agent", on: {change: () => paintCloudOrders()}});
    const field = h("textarea", {class: "field", rows: 2, required: true, "aria-label": "Message to the cloud agent", placeholder: "Message; it is public on the pull request", "data-no-history": "a message to one cloud agent is written once"});
    const told = h("p", {class: "muted", "aria-live": "polite"});
    const form = h("form", {class: "cloud-write-form", on: {submit: async (event) => {
      event.preventDefault();
      const [text, name] = [field.value, whom.selectedOptions[0] ? whom.selectedOptions[0].textContent : ""];
      const [row] = await cloudSend({keys: [whom.value], kind: "say", text});
      if (row.ok && field.value === text) {
        field.value = "";
      }
      toast(`${name}: ${row.ok ? "message sent" : "message not sent"}`, row.reason ? [row.reason] : [], row.ok);
    }}}, whom, field, h("button", {type: "submit", class: "btn small", "aria-label": "Send the message", "data-tip": "Your passkey signs it"}, icon("bi-send"), "Send"), told);
    const box = h("details", {class: "cloud-write"}, h("summary", {class: "btn small", "data-tip": "Send one cloud agent a message, signed by your passkey"}, icon("bi-chat-left-text"), "Write to one"), form);
    sheetDraft("cloud-words", field);
    box.open = field.value !== "";
    return {box, whom, told};
  }

  /**
   * @returns {HTMLElement} the place above the list of cloud agents: stop and go on for all, a message to one, how far
   * the last order is and, while a stop stands, who has confirmed it. The board takes it in once and calls
   * paintCloudOrders() with every new list.
   */
  function cloudOrderBox() {
    const button = (on, sign, tone, words, tip) => h("button", {type: "button", class: `btn small${tone}`, "data-cloud-switch": on ? "stop" : "go", "data-tip": tip, on: {click: () => cloudStop(on)}}, icon(sign), words);
    const stop = button(true, "bi-stop-circle", " danger", "Stop all", "One signature: GitHub takes no more changes from the cloud agents, and each is told to put its work down");
    const go = button(false, "bi-play-circle", "", "Let all go on", "One signature: GitHub opens their branches again, and each is told to go on");
    const write = cloudWrite();
    const line = h("div", {class: "cloud-order-line", "aria-live": "polite"});
    const told = h("div", {class: "cloud-stop-told"});
    const pause = h("p", {class: "muted"}, "A stop ends no session. Pause one on ", cloudLink(CLOUD_PAUSE, "Sessions on claude.ai", "claude.ai/code"));
    const box = h("section", {class: "cloud-order-box", "aria-label": "Orders to cloud agents"}, stop, go, line, told, pause, write.box);
    cloudOrders.dom = {stop, go, write, line, told, pause};
    paintCloudOrders();
    return box;
  }

  function paintCloudOrders() {
    const {dom} = cloudOrders;
    if (dom === null) {
      return;
    }
    paintCloudOrderLines(dom.line);
    const texts = cloudStopText(nowSeconds());
    dom.told.replaceChildren(...texts.map((text) => h("p", {}, revealed(text))));
    if (!texts.length && document.activeElement === dom.go) {
      dom.stop.focus();
    }
    [dom.go, dom.told, dom.pause].forEach((node) => {
      node.hidden = !texts.length;
    });
    paintCloudWrite(dom.write);
    if (!cloudOrders.busy && !cloudOrderBusy() && nowSeconds() - cloudOrders.at >= CLOUD_POLL) {
      fetchCloudOrders();
    }
  }

  function paintCloudWrite({box, whom, told}) {
    const lanes = cloudReached();
    const keys = lanes.map(cloudKey).join(" ");
    if (whom.dataset.keys !== keys) {
      const picked = whom.value;
      whom.dataset.keys = keys;
      whom.replaceChildren(...lanes.map((lane) => h("option", {value: cloudKey(lane), selected: cloudKey(lane) === picked}, lane.topic)));
    }
    box.hidden = !lanes.length;
    told.replaceChildren(revealed(cloudSaid(whom.value)));
  }

  /**
   * @param {Object} lane a lane of /api/cloud-agents.
   * @returns {HTMLElement|null} the button of its row that asks it to hand over, null for one no message can reach, that is through
   * or that runs under another GitHub user.
   */
  function cloudHandoverButton(lane) {
    if (!cloudReached().includes(lane) || CLOUD_THROUGH.includes(lane.state)) {
      return null;
    }
    return h("button", {type: "button", class: "btn small", "aria-label": `Ask ${lane.topic} to hand over`, "data-focus": `handover:${lane.topic}`, on: {click: async () => {
      const [row] = await cloudSend({keys: [cloudKey(lane)], kind: "handover", text: ""});
      toast(`${lane.topic}: ${row.ok ? "asked to hand over" : "not asked"}`, row.reason ? [row.reason] : [], row.ok);
    }}}, icon("bi-box-arrow-right"), "Ask to hand over");
  }
