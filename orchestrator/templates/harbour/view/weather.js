const HarbourWeather = (() => {
  "use strict";
  const EVENT = "weather:change";
  const WIND_FULL = 15;
  const RAIN_FULL = 8;
  const SNOW_FULL = 2;
  const LEAN = 0.06;
  const FOG_ALPHA = 0.55;
  const STREAKS = 160;
  const STREAK = 0.9;
  const FALL_MS = 900;
  const PUFFS = 6;
  const PUFF_MS = 5000;
  const PENNANT = 1.4;
  const DROOP = 1.35;

  const clamp = (value) => Math.min(1, Math.max(0, value));
  const number = (value) => (typeof value === "number" && Number.isFinite(value) ? value : null);
  const spread = (at, salt) => {
    const value = Math.sin(at * 12.9898 + salt * 78.233) * 43758.5453;
    return value - Math.floor(value);
  };
  const safely = (get) => {
    try {
      return get();
    } catch {
      return null;
    }
  };

  function parsed(state) {
    if (!state || typeof state !== "object" || !state.wind || typeof state.wind !== "object") {
      return null;
    }
    const speed = number(state.wind.speed);
    const direction = number(state.wind.direction);
    if (speed === null || direction === null) {
      return null;
    }
    const latitude = typeof state.cell === "string" ? Number(state.cell.split("/")[0]) : 0;
    const side = latitude < 0 ? -1 : 1;
    return {
      x: side * Math.sin((direction * Math.PI) / 180),
      strength: clamp(speed / WIND_FULL),
      rain: clamp((number(state.rain) || 0) / RAIN_FULL),
      snow: clamp((number(state.snow) || 0) / SNOW_FULL),
      fog: clamp(number(state.fog) || 0),
      credit: typeof state.credit === "string" ? state.credit : "",
    };
  }

  /**
   * @param {*} state window.weather.state, or the detail of its weather:change event.
   * @returns {Object|null} {x, strength, rain, snow, fog, credit} the Harbour draws from: x the screen side the wind
   * blows to, -1 left to 1 right, the view facing the equator (east on the left north of it, on the right south of
   * it, by the latitude of state.cell); strength the wind speed over WIND_FULL; rain, snow and fog 0 to 1; credit the
   * provider's line. null for anything else, a state whose fields throw included.
   */
  const read = (state) => safely(() => parsed(state));

  /**
   * @param {Object|null} weather read()'s weather.
   * @returns {number} the skew a sail leans by in the wind, 0 without weather.
   */
  const lean = (weather) => (weather ? weather.x * weather.strength * LEAN : 0);

  /**
   * @param {Object|null} weather read()'s weather.
   * @param {number} t milliseconds.
   * @returns {number[][]} the pennant at a mast top as [[x, y], ...] in world units from the top: it hangs down in a
   * calm and stands out to the side the wind blows to, fluttering with its strength.
   */
  function pennant(weather, t) {
    const strength = weather ? weather.strength : 0;
    const side = weather && weather.x < 0 ? -1 : 1;
    const angle = (1 - strength) * DROOP + Math.sin(t / (260 - 160 * strength)) * 0.12 * strength;
    const tip = [side * PENNANT * Math.cos(angle), PENNANT * Math.sin(angle)];
    return [[0, 0], tip, [0, PENNANT * 0.35]];
  }

  /**
   * @param {Object|null} weather read()'s weather.
   * @param {number} t milliseconds.
   * @returns {Object[]} PUFFS puffs {dx, dy, r, alpha} in world units from a chimney: each rises, swells and fades over
   * PUFF_MS, blown flat and aside by the wind.
   */
  function smoke(weather, t) {
    const strength = weather ? weather.strength : 0;
    const x = weather ? weather.x : 0;
    return Array.from({length: PUFFS}, (_, at) => {
      const age = ((t / PUFF_MS) + at / PUFFS) % 1;
      return {dx: x * strength * age * 4, dy: -age * 3 * (1 - 0.7 * strength), r: 0.3 + age * 0.8, alpha: (1 - age) * 0.35};
    });
  }

  /**
   * @param {Object|null} weather read()'s weather.
   * @param {Object} rect {x0, y0, x1, y1} the world rectangle to fill.
   * @param {number} t milliseconds.
   * @returns {Object[]} the rain and snow streaks {x0, y0, x1, y1, snow} in world units inside rect, as many as the
   * rain asks for, falling over FALL_MS and slanting with the wind; none without weather.
   */
  function streaks(weather, rect, t) {
    if (!weather) {
      return [];
    }
    const [w, h] = [rect.x1 - rect.x0, rect.y1 - rect.y0];
    const drops = Math.round(STREAKS * weather.rain);
    const flakes = Math.round(STREAKS * weather.snow);
    const slant = weather.x * weather.strength * 0.6;
    return Array.from({length: drops + flakes}, (_, at) => {
      const snow = at >= drops;
      const fall = ((t / (snow ? FALL_MS * 4 : FALL_MS)) + spread(at, 1)) % 1;
      const [x, y] = [rect.x0 + spread(at, 2) * w, rect.y0 + fall * h];
      const length = snow ? 0.1 : STREAK;
      return {x0: x, y0: y, x1: x + slant * length, y1: y + length, snow};
    });
  }

  /**
   * @param {Object|null} weather read()'s weather.
   * @returns {number} the alpha of the fog veil over the bay, 0 without weather.
   */
  const fog = (weather) => (weather ? weather.fog * FOG_ALPHA : 0);

  /**
   * @param {Object|null} weather read()'s weather.
   * @returns {boolean} whether its rain, snow, smoke or flags move.
   */
  const moving = (weather) => Boolean(weather && (weather.rain > 0 || weather.snow > 0 || weather.strength > 0));

  /**
   * @param {EventTarget} target the document, where the weather layer fires its events.
   * @param {Function} heard (weather) => void, called with read()'s weather of each weather:change, null when its
   * detail is missing, malformed or throws.
   * @returns {Function} stops listening.
   */
  function listen(target, heard) {
    const handler = (event) => heard(read(safely(() => event.detail)));
    target.addEventListener(EVENT, handler);
    return () => target.removeEventListener(EVENT, handler);
  }

  return {EVENT, read, lean, pennant, smoke, streaks, fog, moving, listen};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourWeather;
}
