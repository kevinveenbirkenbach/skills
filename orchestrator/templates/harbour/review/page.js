  const HARBOUR_REVIEW_SCALLOPS = 9;

  /**
   * @param {string} digit one digit of a waiting run's place.
   * @returns {Function} (ctx, box, colors) => void: paints it on a paper plate.
   */
  const harbourReviewDigit = (digit) => (ctx, box, colors) => {
    ctx.save();
    ctx.fillStyle = colors.bg;
    ctx.fillRect(box.x, box.y, box.w, box.h);
    HarbourBrush.letter(ctx, box, HarbourBrush.colours(document)("text"), box.h * 0.8, digit);
    ctx.restore();
  };

  /**
   * @param {string} tone the pill tone of the lamp.
   * @param {string} glyph the sign on it, so the state never hangs on the colour alone.
   * @returns {Function} (ctx, box, colors) => void: paints the lamp in the colours of the current theme.
   */
  const harbourReviewLamp = (tone, glyph) => (ctx, box, colors) => HarbourBrush.badge(ctx, box, HarbourBrush.colours(document)(tone), colors.bg, glyph);

  /**
   * @param {string} tone the pill tone of the verdict.
   * @param {string} glyph the sign of the verdict.
   * @returns {Function} (ctx, box, colors) => void: paints a wax seal, a lamp whose edge bulges as pressed wax does.
   */
  const harbourReviewSeal = (tone, glyph) => (ctx, box, colors) => {
    const wax = HarbourBrush.colours(document)(tone);
    for (let at = 0; at < HARBOUR_REVIEW_SCALLOPS; at += 1) {
      const turn = (2 * Math.PI * at) / HARBOUR_REVIEW_SCALLOPS;
      HarbourBrush.disc(ctx, box.x + box.w * (0.5 + 0.39 * Math.cos(turn)), box.y + box.h * (0.5 + 0.39 * Math.sin(turn)), box.w * 0.15, wax, null);
    }
    harbourReviewLamp(tone, glyph)(ctx, {x: box.x + box.w * 0.075, y: box.y + box.h * 0.075, w: box.w * 0.85, h: box.h * 0.85}, colors);
  };

  /**
   * @param {Object} payload the Harbour's "open" event {entity, node}.
   * Opens the queue job of a run the queue holds, the Match deck for one that left it; leaves every other entity alone.
   */
  function harbourReviewOpen({entity}) {
    if (entity.kind !== HarbourReview.KIND) {
      return;
    }
    if ((state.queue_jobs || []).some((job) => job.id === entity.job)) {
      openQueueJob(entity.job);
    } else {
      go("match", null);
    }
  }

  const harbourReviewRuns = (input) => (input.harbour && input.harbour.review_runs) || [];

  [..."0123456789"].forEach((digit) => HarbourRegistry.register("paint", {id: `${HarbourReview.DIGIT}-${digit}`, draw: harbourReviewDigit(digit)}));
  Object.entries(ReviewRuns.LENSES).forEach(([lens, {tone, glyph}]) => HarbourRegistry.register("paint", {id: `${HarbourReview.LAMP}-${lens}`, draw: harbourReviewLamp(tone, glyph)}));
  Object.entries(HarbourReview.SEALS).forEach(([verdict, glyph]) => HarbourRegistry.register("paint", {id: `${HarbourReview.SEAL}-${verdict}`,
    draw: harbourReviewSeal(ReviewRuns.VERDICTS[verdict], glyph)}));
  HarbourRegistry.register("event", {id: "review-open", on: "open", run: harbourReviewOpen});
  HarbourRegistry.register("entities", {id: "review", entities: (model, scene, input) => HarbourReview.entities(harbourReviewRuns(input), scene, HARBOUR_SPRITES), sig: (input) => HarbourReview.sig(harbourReviewRuns(input))});
  HarbourRegistry.register("sprites", {id: "review", sprites: (model, scene, input) => HarbourReview.sprites(harbourReviewRuns(input), scene, HARBOUR_SPRITES)});
