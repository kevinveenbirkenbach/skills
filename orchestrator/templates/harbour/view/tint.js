const HarbourTint = (() => {
  "use strict";
  const DAY = {desaturate: 0.15, lift: 0.16, multiply: [0.93, 0.99, 1.06], add: [0, 0, 0], sky: [[150, 190, 226], [224, 233, 238]]};
  const NIGHT = {desaturate: 0.4, lift: 0, multiply: [0.3, 0.36, 0.58], add: [0.008, 0.012, 0.035], sky: [[6, 10, 26], [30, 40, 72]]};
  const OFF = {desaturate: 0.55, dim: 0.82};
  const GLOW = {colour: [255, 158, 71], strength: 0.32, sigma: 2.2, least: 4};
  const DAWN = [300, 480];
  const DUSK = [1080, 1260];
  const THEMES = {dark: [0.35, 1], light: [0, 0.75]};
  const STEPS = 16;
  const LUMA = [0.299, 0.587, 0.114];
  const DAY_MINUTES = 1440;
  const MINUTE_MS = 60000;

  const mix = (a, b, t) => a + (b - a) * t;
  const ramp = (value, [from, to]) => Math.min(1, Math.max(0, (value - from) / (to - from)));

  /**
   * @param {number} minutes local minutes since midnight.
   * @param {string} mode the hub theme, document.documentElement.dataset.mode: dark or light.
   * @returns {number} the share of night, 0 by day to 1 by night: night until 05:00, dawn to 08:00, day to 18:00, dusk
   * to 21:00; the dark theme never shows less than THEMES.dark[0] of it, the light one never more than THEMES.light[1].
   */
  function night(minutes, mode) {
    const at = ((minutes % DAY_MINUTES) + DAY_MINUTES) % DAY_MINUTES;
    const share = at < DAWN[1] ? 1 - ramp(at, DAWN) : ramp(at, DUSK);
    const [floor, cap] = THEMES[mode] || THEMES.light;
    return Math.min(cap, Math.max(floor, share));
  }

  const step = (minutes, mode) => Math.round(night(minutes, mode) * STEPS);

  /**
   * @param {number} minutes local minutes since midnight.
   * @param {string} mode the hub theme: dark or light.
   * @returns {Object} the tint of that moment, night() rounded to 1/STEPS: {key, night, desaturate, lift, multiply
   * [r, g, b], add [r, g, b], lamps, glow, sky [top, bottom]}; lamps 0 turns the lamp masks off, 1 keeps their own
   * colour; glow the strength of the additive lamp glow; sky the gradient's colours, 0 to 255.
   */
  function at(minutes, mode) {
    const n = step(minutes, mode) / STEPS;
    const blend = (a, b) => a.map((value, channel) => mix(value, b[channel], n));
    return {
      key: `n${step(minutes, mode)}`,
      night: n,
      desaturate: mix(DAY.desaturate, NIGHT.desaturate, n),
      lift: mix(DAY.lift, NIGHT.lift, n),
      multiply: blend(DAY.multiply, NIGHT.multiply),
      add: blend(DAY.add, NIGHT.add),
      lamps: n,
      glow: GLOW.strength * n,
      sky: [blend(DAY.sky[0], NIGHT.sky[0]).map(Math.round), blend(DAY.sky[1], NIGHT.sky[1]).map(Math.round)],
    };
  }

  /**
   * @param {Object} tint {desaturate, lift, multiply, add}.
   * @returns {Object} {m, b}: the tint as one affine map on colours of 0 to 1, out[i] = m[3i..3i+2] · in + b[i]:
   * desaturate toward the luma, lift toward white, multiply, add.
   */
  function matrix(tint) {
    const m = [];
    const b = [];
    for (let row = 0; row < 3; row += 1) {
      const scale = tint.multiply[row] * (1 - tint.lift);
      for (let column = 0; column < 3; column += 1) {
        m.push(scale * ((row === column ? 1 - tint.desaturate : 0) + tint.desaturate * LUMA[column]));
      }
      b.push(tint.multiply[row] * tint.lift + tint.add[row]);
    }
    return {m, b};
  }

  const apply = ({m, b}, [r, g, u]) => [0, 1, 2].map((row) => m[row * 3] * r + m[row * 3 + 1] * g + m[row * 3 + 2] * u + b[row]);

  /**
   * @param {number[]} rgb a colour, 0 to 255.
   * @param {Object} tint at()'s tint.
   * @param {number} [haze] how far the colour fades toward hazeColour, 0 to 1.
   * @param {number[]} [hazeColour] 0 to 255.
   * @returns {number[]} the colour as the tinted art shows it, 0 to 255, rounded and clamped.
   */
  function colour(rgb, tint, haze = 0, hazeColour = [0, 0, 0]) {
    const tinted = apply(matrix(tint), rgb.map((value) => value / 255));
    return tinted.map((value, channel) => Math.round(Math.min(255, Math.max(0, mix(value * 255, hazeColour[channel], haze)))));
  }

  /**
   * @param {Uint8ClampedArray} data RGBA pixels of a picture, changed in place.
   * @param {Uint8ClampedArray|null} lamps the RGBA pixels of its lamp layer, the same size, whose alpha over the art's
   * alpha is the lamp mask; null without lamps.
   * @param {Object} tint at()'s tint.
   * @param {number} [haze] 0 to 1, how far every pixel fades toward hazeColour.
   * @param {number[]} [hazeColour] 0 to 255.
   * @returns {Uint8ClampedArray} data: tinted; inside the mask the lamp's own colour by night, the tinted colour
   * desaturated and dimmed by day (OFF), blended by tint.lamps.
   */
  function pixels(data, lamps, tint, haze = 0, hazeColour = [0, 0, 0]) {
    const {m, b} = matrix(tint);
    const own = OFF.dim * (1 - OFF.desaturate);
    const shared = OFF.dim * OFF.desaturate;
    const keep = 1 - haze;
    const [fogR, fogG, fogB] = hazeColour.map((value) => value * haze);
    for (let at = 0; at < data.length; at += 4) {
      const alpha = data[at + 3];
      if (!alpha) {
        continue;
      }
      const r = data[at] / 255;
      const g = data[at + 1] / 255;
      const u = data[at + 2] / 255;
      let red = m[0] * r + m[1] * g + m[2] * u + b[0];
      let green = m[3] * r + m[4] * g + m[5] * u + b[1];
      let blue = m[6] * r + m[7] * g + m[8] * u + b[2];
      const mask = lamps ? Math.min(1, lamps[at + 3] / alpha) : 0;
      if (mask > 0) {
        const grey = shared * (LUMA[0] * red + LUMA[1] * green + LUMA[2] * blue);
        red = mix(red, mix(own * red + grey, r, tint.lamps), mask);
        green = mix(green, mix(own * green + grey, g, tint.lamps), mask);
        blue = mix(blue, mix(own * blue + grey, u, tint.lamps), mask);
      }
      data[at] = red * 255 * keep + fogR;
      data[at + 1] = green * 255 * keep + fogG;
      data[at + 2] = blue * 255 * keep + fogB;
    }
    return data;
  }

  /**
   * @param {Date} date a moment.
   * @returns {number} its local minutes since midnight.
   */
  const minutesOf = (date) => date.getHours() * 60 + date.getMinutes();

  /**
   * @param {Date} date a moment.
   * @param {string} mode the hub theme: dark or light.
   * @returns {number|null} milliseconds from date to the first later minute whose tint (at()'s key) differs; null when
   * no minute of the next day differs.
   */
  function change(date, mode) {
    const now = minutesOf(date);
    for (let ahead = 1; ahead <= DAY_MINUTES; ahead += 1) {
      if (step(now + ahead, mode) !== step(now, mode)) {
        return ahead * MINUTE_MS - date.getSeconds() * 1000 - date.getMilliseconds();
      }
    }
    return null;
  }

  return {GLOW, STEPS, night, at, matrix, colour, pixels, minutesOf, change};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourTint;
}
