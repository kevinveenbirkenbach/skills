/**
 * @returns nothing. Both drivers run it in every document before the scripts of the page; from then on that document has
 * window.e2eWaits and writes down the work it has open, so a wait ends with what it waits for instead of after a guessed
 * time. need, needWithin, rest, painted and dwell are also there by their bare names; until and sleep are not: the kit has
 * its own of these names. sleep(ms) is the plain timer under the polls of the kit, and late holds one sentence for every wait that
 * ended without what it waited for
 */
export function pageWaits() {
  if (window.e2eWaits) {
    return;
  }
  const SHORT_MS = 1000;
  const NEED_MS = 8000;
  const OWED_MS = 30000;
  const POLL_MS = 50;
  const UNTIL_MS = 200;
  const QUIET_FRAMES = 4;
  const SCROLL_FRAMES = 120;
  const FEW_FRAMES = 6;
  const ROUNDS = 3;
  const [later, forget, frame, clock] = [window.setTimeout.bind(window), window.clearTimeout.bind(window), window.requestAnimationFrame.bind(window), window.performance.now.bind(window.performance)];
  const open = new Set();
  const timers = new Map();
  const loaded = new WeakSet();
  const late = [];
  let scrolled = -Infinity;

  const sleep = (ms) => new Promise((resolve) => {
    later(resolve, ms);
  });
  /**
   * @param count how many frames to wait for
   * @param why for more than FEW_FRAMES, which are a time as well: why they have to pass
   * @returns once that many frames are drawn; it throws when many frames have no reason
   */
  const painted = async (count, why) => {
    if (count > FEW_FRAMES && (typeof why !== "string" || !why.trim())) {
      throw new Error(`painted(${count}) does not say why so many frames have to pass: use need() or rest() to wait for something`);
    }
    for (let left = count; left > 0; left -= 1) {
      await new Promise((resolve) => {
        frame(resolve);
      });
    }
  };

  const begin = (label) => {
    const entry = {label};
    entry.done = new Promise((resolve) => {
      entry.end = () => {
        open.delete(entry);
        resolve();
      };
    });
    open.add(entry);
    return entry;
  };
  const during = (label, promise) => {
    const entry = begin(label);
    return promise.finally(entry.end);
  };
  const pathOf = (url) => String(url).replace(window.location.origin, "");

  const ask = window.fetch.bind(window);
  window.fetch = (...args) => {
    const [input, init] = args;
    const named = [init, input].find((one) => one && one.method);
    const method = named ? named.method : "GET";
    return during(() => `${method} ${pathOf(input && input.url ? input.url : input)}`, ask(...args));
  };
  const follow = (owner, names, label) => names.filter((name) => owner && typeof owner[name] === "function").forEach((name) => {
    const real = owner[name];
    owner[name] = function followed(...args) {
      const answer = real.apply(this, args);
      return answer && typeof answer.then === "function" ? during(() => `${label(this)} ${name}`, answer) : answer;
    };
  });
  const prototype = (name) => (window[name] ? window[name].prototype : null);
  follow(prototype("Response"), ["json", "text", "arrayBuffer", "blob"], (answer) => `the answer of ${pathOf(answer.url)}`);
  follow(prototype("Blob"), ["text", "arrayBuffer"], () => "file");
  follow(prototype("CredentialsContainer"), ["get", "create"], () => "passkey");
  follow(prototype("SubtleCrypto"), ["digest"], () => "crypto");
  follow(prototype("Clipboard"), ["writeText"], () => "clipboard");
  follow(prototype("MediaDevices"), ["getUserMedia"], () => "microphone");
  follow(prototype("BaseAudioContext"), ["decodeAudioData"], () => "audio");
  follow(prototype("HTMLImageElement"), ["decode"], (image) => pathOf(image.src));
  follow(window, ["createImageBitmap"], () => "image");
  const canvas = prototype("HTMLCanvasElement");
  if (canvas) {
    const toBlob = canvas.toBlob;
    canvas.toBlob = function followed(take, ...rest) {
      during(() => "picture", new Promise((resolve) => {
        toBlob.call(this, (blob) => {
          resolve();
          take(blob);
        }, ...rest);
      }));
    };
  }

  let running = null;
  window.setTimeout = (task, ms, ...rest) => {
    if (typeof task !== "function" || Number(ms) > SHORT_MS) {
      return later(task, ms, ...rest);
    }
    const entry = begin(() => `timer of ${task.name || String(task).slice(0, 80)}`);
    if (task === running) {
      entry.end();
    }
    const id = later((...given) => {
      timers.delete(id);
      const before = running;
      running = task;
      try {
        task(...given);
      } finally {
        running = before;
        entry.end();
      }
    }, ms, ...rest);
    timers.set(id, entry);
    return id;
  };
  const clearing = (real) => (id) => {
    const entry = timers.get(id);
    if (entry) {
      timers.delete(id);
      entry.end();
    }
    real(id);
  };
  window.clearTimeout = clearing(forget);
  window.clearInterval = clearing(window.clearInterval.bind(window));

  window.addEventListener("scroll", () => {
    scrolled = clock();
  }, {capture: true, passive: true});
  const ended = (event) => event.target instanceof window.HTMLScriptElement && loaded.add(event.target);
  document.addEventListener("load", ended, true);
  document.addEventListener("error", ended, true);

  const leftOf = (motion) => {
    const {endTime} = motion.effect ? motion.effect.getComputedTiming() : {endTime: Infinity};
    const left = endTime - motion.currentTime;
    return motion.playbackRate === 0 ? left : left / Math.abs(motion.playbackRate);
  };
  const nameOf = (motion) => {
    const on = motion.effect ? motion.effect.target : null;
    return `motion ${motion.animationName || motion.transitionProperty || motion.id || ""} of ${on ? `${on.tagName.toLowerCase()}.${on.getAttribute("class") || ""}` : "nothing"}`;
  };
  const heard = (target, types) => new Promise((resolve) => {
    types.forEach((type) => target.addEventListener(type, resolve, {once: true}));
  });
  const owed = () => [
    ...open,
    ...(document.readyState === "complete" ? [] : [{label: () => "the page itself", done: heard(window, ["load"])}]),
    ...document.getAnimations().filter((motion) => motion.playState === "running" && leftOf(motion) <= SHORT_MS).map((motion) => ({label: () => nameOf(motion), moves: true, done: Promise.race([motion.finished.catch(() => null), sleep(leftOf(motion))])})),
    ...[...document.scripts].filter((node) => node.src && !loaded.has(node)).map((node) => ({label: () => pathOf(node.src), done: heard(node, ["load", "error"])})),
  ];

  /**
   * @param ms the time to wait at most
   * @returns true once the page has nothing open any more and has drawn it: the hub has answered every request, the short
   * timers have run, the transitions and the scrolling have ended; false after ms, and false with a sentence in late when a
   * motion of one name begins again after ROUNDS rounds. It does not see a module fetched by
   * import(), a frame that loads and a motion the page draws by hand in requestAnimationFrame (the dial's hand, the 3D
   * camera): name what they bring with need()
   */
  const restWithin = async (ms) => {
    const end = clock() + ms;
    const seen = [];
    let frames = SCROLL_FRAMES;
    const spent = (entry) => seen.filter((name) => name === entry.name).length >= ROUNDS;
    const named = () => owed().map((entry) => ({...entry, name: entry.label()}));
    const waitedFor = () => named().filter((entry) => !spent(entry));
    for (let still = 0; still < QUIET_FRAMES;) {
      const work = waitedFor();
      const names = new Set(work.map((entry) => entry.name));
      seen.push(...names);
      if (work.length) {
        still = 0;
        const all = Promise.all(work.map((entry) => entry.done)).then(() => true);
        if (!(await Promise.race([all, sleep(Math.max(0, end - clock())).then(() => false)]))) {
          late.push(`the page still had open after ${ms} ms: ${[...names].join(", ")}`);
          return false;
        }
      }
      const from = clock();
      await painted(1);
      frames -= 1;
      still = scrolled >= from && frames > 0 ? 0 : still + 1;
    }
    const moving = new Set(named().filter((entry) => entry.moves && spent(entry)).map((entry) => entry.name));
    if (moving.size) {
      late.push(`the page still moved after ${ROUNDS} rounds: ${[...moving].join(", ")}`);
    }
    return !moving.size;
  };

  const rest = () => restWithin(OWED_MS);

  const poll = async (check, ms, between) => {
    const end = clock() + ms;
    let why = null;
    const look = async () => {
      try {
        const found = await check();
        why = null;
        return found;
      } catch (error) {
        why = error;
        return null;
      }
    };
    while (clock() < end) {
      const found = await look();
      if (found) {
        return {found};
      }
      await between();
    }
    await rest();
    return {found: await look(), why};
  };
  /**
   * @param ms the time to wait at most
   * @param what what the page has to bring, for the sentence of the error
   * @param check () => what is looked for, something falsy while it is not there
   * @returns the first true answer of check, looked for once more after rest() when the time is over: a hub that still owes
   * an answer is slow, not wrong; without one it throws "<what> did not come within <ms> ms"
   */
  const needWithin = async (ms, what, check) => {
    const {found, why} = await poll(check, ms, () => sleep(POLL_MS));
    if (!found) {
      throw new Error(`${what} did not come within ${ms} ms${why ? `; the last look failed with ${why}` : ""}`);
    }
    return found;
  };
  const need = (what, check) => needWithin(NEED_MS, what, check);
  /**
   * @param check as need() takes it
   * @param ms the time to wait at most
   * @param between () => what happens between two looks, such as turning a page
   * @returns the same as need(), but null and a sentence in late without an answer: for a test that asserts the null itself
   */
  const untilTurned = async (check, ms, between) => {
    const {found, why} = await poll(check, ms, between);
    if (!found) {
      late.push(`${String(check).replace(/^\(\) => /, "").replace(/\s+/g, " ").slice(0, 200)} stayed ${why || found} for ${ms} ms`);
    }
    return found || null;
  };
  const until = (check, ms) => untilTurned(check, ms, () => sleep(UNTIL_MS));
  /**
   * @param ms a time that has to pass because the time itself is what the test is about
   * @param why says so
   * @returns once it has passed; it throws without a reason
   */
  const dwell = (ms, why) => {
    if (typeof why !== "string" || !why.trim()) {
      throw new Error(`dwell(${ms}) does not say why this time has to pass: use need() or rest() to wait for something`);
    }
    return sleep(ms);
  };
  window.e2eWaits = {need, needWithin, until, untilTurned, rest, restWithin, painted, dwell, sleep, late};
  Object.assign(window, {need, needWithin, rest, painted, dwell});
}
