const HarbourSynth = (() => {
  "use strict";
  const MASTER = 0.5;
  const RAMP_S = 0.4;
  const FADE_CONSTANTS = 4;
  const RATE = 22050;
  const LOOPS = {
    waves: {seconds: 8, filter: ["lowpass", 600, 0.7]},
    gulls: {seconds: 7, filter: null},
    hammer: {seconds: 2.4, filter: null},
    rain: {seconds: 4, filter: ["highpass", 1200, 0.7]},
    wind: {seconds: 6, filter: ["bandpass", 350, 0.7]},
  };

  /**
   * @param {number} seed a whole number.
   * @returns {Function} () => a pseudo-random number from -1 to 1, the same series for the same seed.
   */
  function noise(seed) {
    let state = seed >>> 0 || 1;
    return () => {
      state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
      return state / 2147483648 - 1;
    };
  }

  const SAMPLES = {
    waves(t, seconds, random, held) {
      held.value = 0.98 * held.value + 0.02 * random();
      return held.value * 6 * (0.55 + 0.45 * Math.sin((2 * Math.PI * t) / seconds));
    },
    gulls(t) {
      const cry = [0.4, 1.1, 4.2].map((start) => t - start).find((age) => age >= 0 && age < 0.35);
      if (cry === undefined) {
        return 0;
      }
      const pitch = 1700 - 1600 * cry + 40 * Math.sin(2 * Math.PI * 28 * cry);
      return 0.35 * Math.sin(2 * Math.PI * pitch * cry) * Math.sin((Math.PI * cry) / 0.35);
    },
    hammer(t, seconds, random) {
      const age = t % 0.6;
      return age < 0.09 ? Math.exp(-age * 45) * (0.6 * Math.sin(2 * Math.PI * 190 * age) + 0.3 * random()) : 0;
    },
    rain(t, seconds, random) {
      return 0.35 * random();
    },
    wind(t, seconds, random, held) {
      held.value = 0.97 * held.value + 0.03 * random();
      return held.value * 5 * (0.6 + 0.4 * Math.sin((2 * Math.PI * t) / seconds + 1));
    },
  };

  /**
   * @param {AudioContext} ctx the context.
   * @param {string} name a key of LOOPS and SAMPLES.
   * @returns {AudioBuffer} the loop of that name, computed in code, the same each time.
   */
  function looped(ctx, name) {
    const seconds = LOOPS[name].seconds;
    const buffer = ctx.createBuffer(1, Math.round(seconds * RATE), RATE);
    const data = buffer.getChannelData(0);
    const random = noise(name.length * 7919);
    const held = {value: 0};
    for (let at = 0; at < data.length; at += 1) {
      data[at] = SAMPLES[name](at / RATE, seconds, random, held);
    }
    return buffer;
  }

  const timer = (run, ms) => {
    const id = window.setTimeout(run, ms);
    return () => window.clearTimeout(id);
  };

  /**
   * @param {Function} [make] () => a new AudioContext; the page's, a fake in a probe.
   * @param {Function} [later] (run, ms) => a function that cancels the call; window.setTimeout when left out.
   * @returns {Object} a muted sound engine: it makes no context and no node until on() turns it on.
   */
  const create = (make = () => new window.AudioContext(), later = timer) => ({make, later, ctx: null, master: null, loops: new Map(), on: false, hush: null});

  function wake(engine) {
    if (!engine.ctx) {
      engine.ctx = engine.make();
      engine.master = engine.ctx.createGain();
      engine.master.gain.value = 0;
      engine.master.connect(engine.ctx.destination);
    }
    if (engine.ctx.state === "suspended" && engine.ctx.resume) {
      engine.ctx.resume();
    }
    return engine.ctx;
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {boolean} value whether the Harbour sounds.
   * Turning it on makes the context on first use and fades the sound in over RAMP_S; off fades it out over RAMP_S and
   * suspends the context once the fade has run, unless it is turned on again before.
   */
  function on(engine, value) {
    engine.on = Boolean(value);
    if (engine.hush) {
      engine.hush();
      engine.hush = null;
    }
    if (!engine.on && !engine.ctx) {
      return;
    }
    const ctx = engine.on ? wake(engine) : engine.ctx;
    engine.master.gain.setTargetAtTime(engine.on ? MASTER : 0, ctx.currentTime, RAMP_S / FADE_CONSTANTS);
    if (!engine.on && ctx.suspend) {
      engine.hush = engine.later(() => {
        engine.hush = null;
        ctx.suspend();
      }, RAMP_S * 1000);
    }
  }

  const voice = (ctx, out, type, frequency) => {
    const node = ctx.createOscillator();
    node.type = type;
    node.frequency.value = frequency;
    node.connect(out);
    return node;
  };

  const envelope = (ctx, out, now, peak, attack, hold, release) => {
    const node = ctx.createGain();
    node.gain.setValueAtTime(0.0001, now);
    node.gain.exponentialRampToValueAtTime(peak, now + attack);
    node.gain.setValueAtTime(peak, now + attack + hold);
    node.gain.exponentialRampToValueAtTime(0.0001, now + attack + hold + release);
    node.connect(out);
    return node;
  };

  const RECIPES = {
    bell(ctx, out, now, gain) {
      [[1, 0.5], [2.76, 0.25], [5.4, 0.12]].forEach(([ratio, share]) => {
        const tone = voice(ctx, envelope(ctx, out, now, gain * share, 0.005, 0, 2.8), "sine", 440 * ratio);
        tone.start(now);
        tone.stop(now + 3);
      });
    },
    foghorn(ctx, out, now, gain) {
      const filter = ctx.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.value = 380;
      filter.connect(envelope(ctx, out, now, gain * 0.5, 0.25, 1.4, 0.8));
      [98, 98.7].forEach((frequency) => {
        const tone = voice(ctx, filter, "sawtooth", frequency);
        tone.start(now);
        tone.stop(now + 2.6);
      });
    },
    crackle(ctx, out, now, gain) {
      const length = Math.round(0.7 * RATE);
      const buffer = ctx.createBuffer(1, length, RATE);
      const data = buffer.getChannelData(0);
      const random = noise(31);
      for (let at = 0; at < length; at += 1) {
        data[at] = random() * (Math.abs(random()) > 0.7 ? 0.9 : 0.15);
      }
      const filter = ctx.createBiquadFilter();
      filter.type = "bandpass";
      filter.frequency.value = 1800;
      filter.Q.value = 1.5;
      filter.connect(envelope(ctx, out, now, gain * 0.6, 0.01, 0.5, 0.18));
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(filter);
      source.start(now);
    },
    siren(ctx, out, now, gain) {
      const tone = voice(ctx, envelope(ctx, out, now, gain * 0.35, 0.1, 2.1, 0.3), "triangle", 640);
      for (let cycle = 0; cycle < 3; cycle += 1) {
        tone.frequency.linearRampToValueAtTime(920, now + cycle * 0.8 + 0.4);
        tone.frequency.linearRampToValueAtTime(640, now + cycle * 0.8 + 0.8);
      }
      tone.start(now);
      tone.stop(now + 2.6);
    },
  };

  /**
   * @param {Object} engine create()'s engine.
   * @param {string} cue a key of RECIPES: bell, foghorn, crackle or siren.
   * @param {Object|null} place HarbourCues.audible()'s {pan, gain}; null for a sound outside the view.
   * @returns {boolean} whether it sounded: never while the engine is off or the place is null, which make no node.
   */
  function play(engine, cue, place) {
    if (!engine.on || !place || !Object.hasOwn(RECIPES, cue)) {
      return false;
    }
    const ctx = wake(engine);
    const panner = ctx.createStereoPanner();
    panner.pan.value = place.pan;
    panner.connect(engine.master);
    RECIPES[cue](ctx, panner, ctx.currentTime, place.gain);
    return true;
  }

  /**
   * @param {Object} engine create()'s engine.
   * @param {Object} levels HarbourCues.ambience()'s gains by loop name.
   * Glides every loop to its gain, starting a loop the first time its gain rises above 0; nothing while off.
   */
  function ambience(engine, levels) {
    if (!engine.on) {
      return;
    }
    const ctx = wake(engine);
    Object.keys(LOOPS).forEach((name) => {
      const target = levels[name] || 0;
      let loop = engine.loops.get(name);
      if (!loop && target > 0) {
        const gain = ctx.createGain();
        gain.gain.value = 0;
        gain.connect(engine.master);
        const source = ctx.createBufferSource();
        source.buffer = looped(ctx, name);
        source.loop = true;
        const filter = LOOPS[name].filter;
        if (filter) {
          const node = ctx.createBiquadFilter();
          [node.type, node.frequency.value, node.Q.value] = filter;
          node.connect(gain);
          source.connect(node);
        } else {
          source.connect(gain);
        }
        source.start(ctx.currentTime);
        loop = {gain, source};
        engine.loops.set(name, loop);
      }
      if (loop) {
        loop.gain.gain.setTargetAtTime(target, ctx.currentTime, RAMP_S);
      }
    });
  }

  return {LOOPS, RECIPES, noise, looped, create, on, play, ambience};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourSynth;
}
