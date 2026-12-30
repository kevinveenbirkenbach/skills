/**
 * @param {Object} given {began, max}: when the confetti came, on the clock of performance.now(), and how many ms it may
 * take from there until it has landed and faded.
 * @param {Object} page {until, gaps, resting, rain}: the wait of the kit, how far each piece still is from the ground, the
 * opacity of the layer and the layer itself, null once it is gone.
 * @returns {Promise<Object>} landed the gaps and resting the opacity after the landing, gone the ms until the layer was
 * gone or null, over the part that ran past the one deadline: landing, fading or null.
 */
async ({began, max}, {until, gaps, resting, rain}) => {
  const end = began + max;
  const by = async (check) => {
    await until(check, Math.max(0, end - performance.now()));
    return check() && performance.now() <= end;
  };
  const landed = await by(() => gaps().every((gap) => Math.abs(gap) <= 2));
  const found = {landed: gaps(), resting: resting()};
  const faded = await by(() => !rain());
  return {...found, gone: rain() ? null : Math.floor(performance.now() - began), over: landed ? (faded ? null : "fading") : "landing"};
}
