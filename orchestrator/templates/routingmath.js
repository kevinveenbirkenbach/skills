  const RoutingMath = (() => {
    const WEIGHTS = ["quality", "speed", "tokens"];
    const CORNERS = {quality: [120, 14], speed: [14, 196], tokens: [226, 196]};

    /**
     * @param {Object} fractions quality, speed and tokens, each 0 or more.
     * @returns {Object} the same weights in whole percent summing to 100, by largest remainder.
     */
    function rounded(fractions) {
      const total = WEIGHTS.reduce((sum, key) => sum + Math.max(0, fractions[key]), 0) || 1;
      const exact = WEIGHTS.map((key) => (Math.max(0, fractions[key]) / total) * 100);
      const whole = exact.map(Math.floor);
      const order = exact.map((value, at) => [value - whole[at], at]).sort((one, two) => two[0] - one[0] || one[1] - two[1]);
      for (let left = 100 - whole.reduce((sum, value) => sum + value, 0), at = 0; left > 0; left -= 1, at += 1) {
        whole[order[at % 3][1]] += 1;
      }
      return Object.fromEntries(WEIGHTS.map((key, at) => [key, whole[at]]));
    }

    /**
     * @param {number} x the pointer's x in the triangle's viewBox.
     * @param {number} y the pointer's y in the triangle's viewBox.
     * @returns {Object} the weights in whole percent of the nearest point inside the triangle, summing to 100.
     */
    function weightsAt(x, y) {
      const [[ax, ay], [bx, by], [cx, cy]] = WEIGHTS.map((key) => CORNERS[key]);
      const area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy);
      const quality = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / area;
      const speed = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / area;
      return rounded({quality, speed, tokens: 1 - quality - speed});
    }

    /**
     * @param {Object} point the weights in whole percent.
     * @returns {number[]} the point's place in the triangle's viewBox.
     */
    function place(point) {
      return [0, 1].map((axis) => WEIGHTS.reduce((sum, key) => sum + (point[key] / 100) * CORNERS[key][axis], 0));
    }

    return {WEIGHTS, CORNERS, rounded, weightsAt, place};
  })();
