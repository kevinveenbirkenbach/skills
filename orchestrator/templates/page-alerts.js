  const beeps = new Set();

  function silenceBeeps() {
    for (const oscillator of beeps) {
      oscillator.stop();
    }
    beeps.clear();
  }

  function play(kind, volume) {
    const sound = context();
    if (!sound) {
      return;
    }
    const level = Math.max(volume * 0.5, 0.0002);
    duck(Math.max(...TONES[kind].map(([, at, length]) => at + length)));
    for (const [frequency, at, length] of TONES[kind]) {
      const oscillator = sound.createOscillator();
      const gain = sound.createGain();
      const start = sound.currentTime + at;
      oscillator.type = kind === "mayday" ? "square" : "sine";
      oscillator.frequency.value = frequency;
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(level, start + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + length);
      oscillator.connect(gain).connect(sound.destination);
      oscillator.addEventListener("ended", () => beeps.delete(oscillator), {once: true});
      beeps.add(oscillator);
      oscillator.start(start);
      oscillator.stop(start + length + 0.05);
    }
  }

  function notifyLabel() {
    const button = document.getElementById("notify");
    if (!button) {
      return;
    }
    const permission = "Notification" in window ? Notification.permission : "unsupported";
    const labels = {granted: "Notifications on", denied: "Notifications blocked", default: "Enable notifications", unsupported: "Browser has no notifications"};
    relabel(button, "bi-bell", labels[permission] || labels.default);
    button.disabled = permission !== "default";
  }

  /**
   * @param {object} before the channels of the settings the page held until now.
   */
  function syncChannels(before) {
    if (before.sounds && !settings.channels.sounds) {
      silenceBeeps();
    }
    if (before.aloud && !settings.channels.aloud) {
      cancelSpeech();
    }
    drawTitle();
  }

  async function askNotify() {
    if ("Notification" in window) {
      await Notification.requestPermission();
    }
    notifyLabel();
  }

  /**
   * @param {boolean} [resumed] whether this state is the first answer after the page was offline.
   */
  function announce(resumed) {
    const arrived = !resumed && known.now !== null && state.now - known.now <= LIVE_GAP;
    const alarms = new Map(alarmRows().map((row) => [`${row.ts}|${row.from}`, row]));
    const radio = new Set(state.radio.map((row) => `${row.ts}|${row.from}|${row.text.slice(0, 40)}`));
    if (known.inbox !== null && live()) {
      const fresh = state.inbox.filter((item) => !known.inbox.has(keyOf(item)));
      const newAlarms = [...alarms].filter(([key]) => !known.alarms.has(key)).map(([, row]) => row);
      const newRadio = state.radio.filter((row) => !known.radio.has(`${row.ts}|${row.from}|${row.text.slice(0, 40)}`));
      const direct = newRadio.filter((row) => row.to.includes(HUMAN));
      const sounding = newRadio.filter((row) => RadioSet.heard(row, settings.agents, "sound"));
      const present = {mayday: newAlarms.length > 0, review: fresh.some((item) => item.kind !== "operator"), direct: sounding.some((row) => row.to.includes(HUMAN)), radio: sounding.length > 0};
      const kind = radioSet.mode === "silence" || !settings.channels.sounds ? null : Voice.beep(present, tones(), SOUND_KINDS.map(([id]) => id));
      if (kind) {
        play(kind, loudness(kind));
      }
      const lead = kind ? Math.max(...TONES[kind].map(([, at, length]) => at + length)) : 0;
      window.setTimeout(() => speakRows(newRadio, arrived), lead * 1000);
      if (settings.channels.browser && "Notification" in window && Notification.permission === "granted") {
        for (const row of newAlarms) {
          new Notification(`${row.class === "mayday" ? "Mayday" : "Pan-Pan"} from ${dash(row.from)}`, {body: row.text.slice(0, 200), tag: `alarm-${row.ts}`, requireInteraction: row.class === "mayday"});
        }
        for (const item of fresh) {
          new Notification(`${ITEM_LABELS[item.kind]} waiting`, {body: item.title.slice(0, 200), tag: `item-${keyOf(item)}`, requireInteraction: item.kind === "ask"});
        }
        for (const row of direct) {
          new Notification(`Radio from ${dash(row.from)}`, {body: row.text.slice(0, 200), tag: `direct-${row.ts}`});
        }
      }
    }
    known.inbox = new Set(state.inbox.map(keyOf));
    known.alarms = new Set(alarms.keys());
    known.radio = radio;
    known.now = state.now;
    for (const batch of state.pending) {
      if (!known.batches.has(batch.id)) {
        known.batches.add(batch.id);
        const source = batch.source.startsWith("rule:") ? "Rule" : batch.items.every((item) => item.verb === "dismiss") ? "Delete" : "Grant";
        undoToast(batch, `${source}: ${batch.items.map((item) => short(item.title)).join(", ")}`);
      }
    }
    toastWithdrawn(state.withdrawn || []);
    toastStopped(state.stopped || {});
  }

  /**
   * @param {string} by how the withdraw of a review was proven or which agent took its decision back, withdrawn_by.
   * @param {string} reason its withdrawn_reason.
   * @returns {string} the line the toast and the Stream show for a withdrawn review or decision.
   */
  function withdrawnWords(by, reason) {
    return `withdrawn by ${by}: ${reason}`;
  }

  /**
   * @param {Object} entry a decision its agent took back
   * @returns {Array} who took it back, why and when, and its text
   */
  function takenBack(entry) {
    return [h("p", {class: "text reason"}, revealed(withdrawnWords(entry.ref.withdrawn_by, entry.ref.withdrawn_reason)), " · ", when(entry.ref.withdrawn_ts)), entry.text ? h("p", {class: "text"}, mentionNodes(entry.text, "")) : null];
  }

  /**
   * @param {Object[]} rows the reviews and decisions the state lists as withdrawn lately: each one not listed before shows
   * withdrawnWords() once; the page's first state only marks the ones it lists as seen, so a reload repeats none.
   */
  function toastWithdrawn(rows) {
    if (known.withdrawn !== null && live()) {
      for (const row of rows.filter((entry) => !known.withdrawn.has(entry.id))) {
        notice({title: withdrawnWords(row.by, row.reason), lines: [row.title], tone: "good", attrs: {"data-withdrawn": row.id}});
      }
    }
    known.withdrawn = new Set([...(known.withdrawn || []), ...rows.map((row) => row.id)]);
  }

  /**
   * @param {Object} stop {title, at, cause}: the last time the hub went silent or ended without a clean stop, when it
   * last answered before and why (431), {} for none; each browser shows it once.
   */
  function toastStopped(stop) {
    if (!stop.at || (known.stopped || stored(STORE.stopped, 0)) === stop.at) {
      return;
    }
    known.stopped = stop.at;
    keep(STORE.stopped, stop.at);
    toast(stop.title, [`Last answer ${absolute.format(stop.at * 1000)}: ${stop.cause}`], false);
  }
