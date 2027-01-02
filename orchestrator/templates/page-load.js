  const SSO_LOGIN = "/api/sso/login";
  let loadTicket = 0;
  let appliedTicket = 0;
  let loadsInFlight = 0;

  /**
   * @param {Object} next the state just read, before it takes the place of the last one: when the hub serves another
   * page script than this page runs, as after an update, a notice stays until the operator reloads, and exclusive()
   * signs nothing (ui.aged).
   */
  function noteAge(next) {
    if (next.page !== state.page && !ui.aged) {
      ui.aged = true;
      notice({title: "The hub was updated", lines: [AGED_PAGE], timer: 0, body: h("button", {type: "button", class: "btn small", on: {click: () => window.location.reload()}}, "Reload")});
    }
  }

  async function load() {
    loadTicket += 1;
    const ticket = loadTicket;
    loadsInFlight += 1;
    const abort = new AbortController();
    const timer = window.setTimeout(() => abort.abort(), STATE_TIMEOUT);
    try {
      const response = await fetch(`/api/state?${windowQuery()}`, {cache: "no-store", signal: abort.signal});
      if (response.status === 401) {
        window.location.assign(SSO_LOGIN);
        return;
      }
      if (!response.ok) {
        throw new Error(String(response.status));
      }
      const next = await response.json();
      if (ticket < appliedTicket) {
        return;
      }
      noteAge(next);
      appliedTicket = ticket;
      const previous = state.now;
      const resumed = ui.offline;
      state = withHumans(next);
      forgetRevealed(matchRevealKeys());
      ui.offline = false;
      if (JSON.stringify(state.settings) !== settingsSig) {
        adoptSettings(state.settings);
      }
      tuneMusic(FADE / 1000);
      drawSky();
      announce(resumed);
      render(false);
      drawTime();
      drawAgent();
      drawPerson();
      drawOperatorAvatar();
      drawQueueJobs();
      noticeLate();
      drawStream(true);
      fieldMarksAll();
      if (motion.current.size === 0 || ui.asOf !== motion.asOf) {
        const first = motion.current.size === 0;
        motion.asOf = ui.asOf;
        relayout(first ? 0 : ui.playing ? 450 : MOVE);
      }
      pulses(state.radio.filter((row) => row.ts > previous));
    } catch {
      if (ticket > appliedTicket) {
        ui.offline = true;
        tick();
      }
    } finally {
      window.clearTimeout(timer);
      loadsInFlight -= 1;
      if (refreshQueued && !loadsInFlight) {
        refreshQueued = false;
        refresh();
      }
    }
  }

  function poll() {
    refresh();
  }

  const SELECTION_HOLD = 20000;
  let selectedSince = 0;
  let refreshQueued = false;

  /**
   * @returns {void} loads the state unless the page is busy, playing, hidden or holding a selection; a refresh asked
   * while a load is still in flight is kept and runs when that load ends, because that load may have been read before
   * the change the refresh was asked for.
   */
  function refresh() {
    const selected = String(window.getSelection()).length > 0;
    selectedSince = selected ? selectedSince || Date.now() : 0;
    if (loadsInFlight) {
      refreshQueued = true;
      return;
    }
    if (!ui.busy && !ui.playing && !document.hidden && (!selected || Date.now() - selectedSince >= SELECTION_HOLD)) {
      load();
    }
  }

  /**
   * @returns {void} polls the event stream each follow tick while the live Stream is shown; after an unchanged answer
   * (304) it skips every other tick, so a quiet stream costs the hub one events build per two ticks and the first change
   * brings it back to every tick.
   */
  function follow() {
    if (ui.screen === "stream" && live() && !document.hidden) {
      stream.rested = stream.quiet && !stream.rested;
      if (!stream.rested) {
        fetchEvents();
      }
    }
  }

  const CLOSED_POLL = 2000;
  const closedWatch = {seen: null, busy: false, primed: false};

  /**
   * @returns {Promise<void>} settled once the hub's count of closed cards (/api/match/closed) is read; the first read,
   * taken at start beside the page's own first loads, only sets the baseline; when the count moved since the last
   * read, an open Match deck fetches its cards, once more after a read under way, and the state reloads at once instead of at their next interval, so a card answered in Claude or another browser leaves within
   * one CLOSED_POLL.
   */
  async function watchClosed() {
    if (closedWatch.busy) {
      return;
    }
    closedWatch.busy = true;
    try {
      const response = await fetch("/api/match/closed", {cache: "no-store"});
      const data = response.ok ? await response.json() : null;
      const moved = Boolean(data) && data.closed !== closedWatch.seen && closedWatch.primed;
      if (data) {
        Object.assign(closedWatch, {seen: data.closed, primed: true});
      }
      if (moved && matchShown()) {
        fetchMatch(true);
      }
      if (moved) {
        refresh();
      }
    } catch {
      closedWatch.seen = null;
    } finally {
      closedWatch.busy = false;
    }
  }
