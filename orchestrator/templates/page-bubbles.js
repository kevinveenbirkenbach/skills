  const BUBBLE_FONT = "/vendor/comic-neue.woff2";
  const BUBBLE_FADE = 400;
  const ORBIT_REACH = 34;
  const ORBIT_FACE = 26;
  const ORBIT_FRONT = ORBIT_REACH + ORBIT_FACE;
  const ORBIT_GAP = ORBIT_FACE + 6;
  const bubbles = {shown: new Map(), faces: new Map(), frame: 0, font: null, quiet: [], waiting: [], picked: null, pickTimer: 0, warned: 0};

  function bubbleLayer() {
    return document.getElementById("bubbles");
  }

  function bubbleFont() {
    // The CSP has no font-src, so a url() face is refused; a face built from fetched bytes loads nothing itself.
    if (!bubbles.font) {
      bubbles.font = fetch(BUBBLE_FONT, {cache: "force-cache"})
        .then((response) => (response.ok ? response.arrayBuffer() : Promise.reject(new Error(String(response.status)))))
        .then((data) => new FontFace("Comic Neue", data, {style: "normal", weight: "400"}).load())
        .then((loaded) => document.fonts.add(loaded))
        .catch(() => null);
    }
    return bubbles.font;
  }

  function bubbleNode(item) {
    const words = h("span", {class: "bubble-words", "aria-hidden": "true"});
    const name = nameOf(item.who);
    const node = notice({title: name, lead: ringedFace(item.who), body: [words], loose: true, timer: 0, cls: "speech-bubble", attrs: {role: null, "data-who": item.who}, hint: `Close: skip this message from ${name} and go on with the next`, onClose: () => skipBubble(item)});
    return {node, words};
  }

  function unpick() {
    window.clearTimeout(bubbles.pickTimer);
    Object.assign(bubbles, {picked: null, pickTimer: 0});
  }

  /**
   * @param {object} item the read-aloud, silent, queued or quiet item whose bubble the operator closes; its notice X
   * has already started the bubble's vanish.
   */
  function skipBubble(item) {
    bubbles.shown.delete(item);
    if (bubbles.picked === item) {
      unpick();
    }
    if (bubbles.quiet.includes(item)) {
      window.clearTimeout(item.timer);
      bubbles.quiet = bubbles.quiet.filter((other) => other !== item);
    } else if (speech.pending.includes(item)) {
      speech.pending = speech.pending.filter((other) => other !== item);
    } else if (speech.item === item && speech.timer) {
      endSilent();
      drawSpeaker();
      pump();
    } else if (speech.item === item) {
      const playing = speech.source;
      Object.assign(speech, {item: null, current: null, source: null, loading: speech.loading === item ? null : speech.loading});
      if (playing) {
        playing.stop();
      }
      drawSpeaker();
    }
    drawBubbles();
  }

  function speakingHead() {
    return speech.current || speech.loading || speech.item;
  }

  function waitingEntries() {
    return Bubbles.plan(speakingHead(), speech.pending, [...bubbles.quiet, ...bubbles.waiting]).filter((entry) => entry.item.bubble !== false);
  }

  function startOne(item) {
    Object.assign(item, {started: performance.now(), duration: Bubbles.reading(saidOf(item).length)});
    item.timer = window.setTimeout(() => {
      bubbles.quiet = bubbles.quiet.filter((other) => other !== item);
      drawBubbles();
    }, item.duration * 1000);
    bubbles.quiet = [...bubbles.quiet, item];
  }

  /**
   * @param {string} who the agent whose ring avatar the operator clicked: its message shows in full at once, a queued
   * row keeps its place in the speech queue and sounds nothing now, a waiting silent bubble starts its reading.
   */
  function pickBubble(who) {
    const entry = waitingEntries().find((candidate) => candidate.who === who);
    if (!entry) {
      return;
    }
    unpick();
    if (bubbles.waiting.includes(entry.item)) {
      bubbles.waiting = bubbles.waiting.filter((other) => other !== entry.item);
      startOne(entry.item);
    }
    bubbles.picked = entry.item;
    bubbles.pickTimer = window.setTimeout(() => {
      unpick();
      drawBubbles();
    }, Bubbles.reading(saidOf(entry.item).length) * 1000);
    drawBubbles();
  }

  function frontOf(head) {
    if (bubbles.picked && ![head, ...speech.pending, ...bubbles.quiet].includes(bubbles.picked)) {
      unpick();
    }
    const front = bubbles.picked || head || bubbles.quiet[0] || null;
    return front && front.bubble !== false ? front : null;
  }

  function orbitFace(who) {
    const name = nameOf(who);
    return h("button", {type: "button", class: "orbit-face", "data-who": who, "aria-label": `${name}: show the message`, title: `${name} has a message: show it now`, on: {click: () => pickBubble(who)}}, ringedFace(who));
  }

  function fadeOut(node) {
    node.classList.add("leaving");
    window.setTimeout(() => node.remove(), BUBBLE_FADE);
  }

  function spotFace(node, home, spot) {
    if (node.parentElement !== home) {
      home.append(node);
    }
    node.style.setProperty("--x", `${fixed(spot.x)}px`);
    node.style.setProperty("--y", `${fixed(spot.y)}px`);
  }

  /**
   * @param {Array<object>} entries one per agent with a message waiting, from Bubbles.plan().
   * @param {object|null} front the item whose bubble shows.
   * @returns {object|null} the front avatar the bubble points at, null while the icon or the avatar is not drawn.
   */
  function drawOrbit(entries, front) {
    const orbit = bubbleLayer().querySelector(".bubble-orbit");
    const ring = orbit.querySelector(".orbit-ring");
    const middle = Bubbles.orbit(document.getElementById("bubbles-toggle").getBoundingClientRect(), ORBIT_REACH + ORBIT_FACE / 2, {width: window.innerWidth, height: window.innerHeight});
    const circling = entries.filter((entry) => !front || entry.who !== front.who).map((entry) => entry.who);
    const present = new Set(front ? [front.who, ...circling] : circling);
    for (const [who, node] of bubbles.faces) {
      if (!present.has(who)) {
        bubbles.faces.delete(who);
        fadeOut(node);
      }
    }
    orbit.hidden = !middle;
    if (!middle) {
      return null;
    }
    orbit.style.left = `${fixed(middle.x)}px`;
    orbit.style.top = `${fixed(middle.y)}px`;
    for (const who of present) {
      if (!bubbles.faces.has(who)) {
        bubbles.faces.set(who, orbitFace(who));
      }
    }
    const spots = calm.matches ? Bubbles.row(circling.length, ORBIT_GAP, ORBIT_FRONT) : Bubbles.ring(circling.length, ORBIT_REACH);
    circling.forEach((who, index) => {
      bubbles.faces.get(who).dataset.front = "false";
      spotFace(bubbles.faces.get(who), ring, spots[index]);
    });
    if (!front) {
      return null;
    }
    const lead = bubbles.faces.get(front.who);
    lead.dataset.front = "true";
    spotFace(lead, orbit, {x: 0, y: ORBIT_FRONT});
    return lead;
  }

  function saidOf(item) {
    return item.words || Bubbles.words(item.line);
  }

  function wordsRead(item) {
    if (!item.started) {
      return 0;
    }
    const [said, floor] = [saidOf(item).length, item.floor || 0];
    return Math.min(said, floor + Bubbles.shown(item.span ?? said - floor, item.duration, (performance.now() - item.started) / 1000));
  }

  /**
   * @param {object|null} item the front item, whose one bubble shows.
   * @param {object|null} avatar its front avatar in the ring: without it, no bubble shows.
   */
  function drawFront(item, avatar) {
    for (const [shown, view] of bubbles.shown) {
      if (shown !== item) {
        bubbles.shown.delete(shown);
        view.node.dataset.read = String(wordsRead(shown));
        fadeOut(view.node);
      }
    }
    if (!item) {
      return;
    }
    if (!bubbles.shown.has(item)) {
      bubbles.shown.set(item, bubbleNode(item));
    }
    const view = bubbles.shown.get(item);
    const said = saidOf(item);
    const count = bubbles.picked === item ? said.length : wordsRead(item);
    const text = said.slice(0, count).join(" ") || "…";
    if (view.words.textContent !== text) {
      view.words.textContent = text;
      view.words.scrollTop = view.words.scrollHeight;
    }
    Object.assign(view.node.dataset, {state: item.quiet ? "quiet" : item.started ? "speaking" : bubbles.picked === item ? "picked" : "waiting", words: String(count)});
    if (view.node.parentElement !== bubbleLayer()) {
      bubbleLayer().append(view.node);
    }
    const spot = Bubbles.place(avatar ? avatar.getBoundingClientRect() : null, {width: view.node.offsetWidth, height: view.node.offsetHeight}, {width: window.innerWidth, height: window.innerHeight});
    view.node.dataset.anchored = String(Boolean(spot));
    if (spot) {
      view.node.style.left = `${fixed(spot.left)}px`;
      view.node.style.top = `${fixed(spot.top)}px`;
      view.node.style.setProperty("--tail", `${fixed(spot.tail)}px`);
    }
  }

  function startQuiet(spoken) {
    const {start, waiting} = Bubbles.admit(bubbles.quiet, bubbles.waiting, new Set(spoken.map((entry) => entry.who)));
    bubbles.waiting = waiting;
    start.forEach(startOne);
  }

  /**
   * @param {Array<object>} items the silent bubbles of the rows one poll brought live, oldest first.
   * @param {number} now the poll's time, epoch seconds: waiting bubbles older than settings.forget leave unshown.
   */
  function quietBubbles(items, now) {
    bubbles.waiting = Voice.fresh(items.reduce(Bubbles.queued, bubbles.waiting), now, settings.forget);
  }

  function drawBubbles() {
    try {
      renderBubbles();
    } catch (error) {
      if (Date.now() - bubbles.warned > SPEECH_QUIET) {
        bubbles.warned = Date.now();
        toast("Drawing speech bubbles failed", [String(error.message || error)], false);
      }
    }
  }

  function renderBubbles() {
    if (!settings.bubbles) {
      return;
    }
    const head = speakingHead();
    startQuiet(Bubbles.plan(head, speech.pending));
    const front = frontOf(head);
    drawFront(front, drawOrbit(waitingEntries(), front));
    if ((bubbles.shown.size || bubbles.faces.size) && !bubbles.frame) {
      bubbles.frame = window.requestAnimationFrame(() => {
        bubbles.frame = 0;
        drawBubbles();
      });
    }
  }

  function clearBubbles() {
    window.cancelAnimationFrame(bubbles.frame);
    bubbles.frame = 0;
    unpick();
    bubbles.shown.clear();
    bubbles.quiet.forEach((item) => window.clearTimeout(item.timer));
    Object.assign(bubbles, {quiet: [], waiting: []});
    for (const node of [...bubbleLayer().querySelectorAll(".speech-bubble"), ...bubbles.faces.values()]) {
      node.remove();
    }
    bubbles.faces.clear();
  }

  function syncBubbles() {
    document.getElementById("bubbles-toggle").setAttribute("aria-pressed", String(settings.bubbles));
    document.querySelectorAll(".radio-bubbles").forEach((button) => button.setAttribute("aria-pressed", String(settings.bubbles)));
    bubbleLayer().hidden = !settings.bubbles;
    if (settings.bubbles) {
      bubbleFont();
      drawBubbles();
    } else {
      clearBubbles();
      dropSilent();
    }
  }

  function toggleBubbles() {
    saveSettings({...settings, bubbles: !settings.bubbles});
  }
