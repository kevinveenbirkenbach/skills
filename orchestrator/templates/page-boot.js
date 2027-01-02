  document.getElementById("palette").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) {
      closePalette();
    }
  });
  document.getElementById("sheet").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) {
      closeSheet();
    }
  });
  popupDialog().addEventListener("click", (event) => {
    if (event.target === event.currentTarget) {
      closePopup();
    }
  });
  syncCalm();
  systemCalm.addEventListener("change", syncCalm);
  motionHint();
  frameBoot();
  document.getElementById("palette-open").addEventListener("click", openPalette);
  document.getElementById("settings-open").addEventListener("click", settingsSheet);
  AvatarBadge.publish(document.documentElement);
  drawOperatorAvatar();
  rankBoot();
  drawSso();
  document.getElementById("operator-avatar").addEventListener("click", (event) => {
    const button = event.currentTarget;
    openAccount(() => button);
  });
  document.getElementById("bubbles-toggle").addEventListener("click", toggleBubbles);
  new MutationObserver(() => noticeTally(noticeStack())).observe(bubbleLayer(), {childList: true});
  startMaster();
  document.addEventListener("click", menuClick);
  document.addEventListener("toggle", menuLinger, true);
  document.addEventListener("toggle", (event) => menuInside(event.target), true);
  document.addEventListener("scroll", placeStations, {capture: true, passive: true});
  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement) {
      document.body.classList.remove("leitstand");
    }
    window.setTimeout(measure, 50);
  });
  document.addEventListener("pointerdown", context, {once: true});
  document.addEventListener("keydown", context, {once: true});
  document.addEventListener("pointerdown", unlock);
  document.addEventListener("keydown", keyboard);
  document.addEventListener("keydown", ctxKeydown);
  document.addEventListener("contextmenu", ctxContextMenu);
  ctxTouchBoot();
  document.addEventListener("selectionchange", feedbackButton);
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("focus", refresh);
  window.addEventListener("hashchange", apply);
  window.addEventListener("resize", measure);
  window.addEventListener("resize", redrawSky);
  window.addEventListener("resize", refresh3d);
  window.addEventListener("resize", placePopup);
  window.addEventListener("resize", placeStations);
  window.addEventListener("resize", repageLeaf);
  window.addEventListener("resize", () => window.requestAnimationFrame(() => document.querySelectorAll("details.menu[open]").forEach(menuInside)));
  tinted(document.documentElement, "--motion", `${QueueTab.MOTION_MS}ms`);
  keyHeader();
  keysBoot();
  skyPanel();
  micWatch();
  slashWatch();
  historyWatch();
  radio.element = radioElement();
  drawSky();
  musicButton();
  syncBubbles();
  syncMusic();
  syncRadio();
  ratesBar();
  accountChipBoot();
  accountNoteBoot();
  notifyLabel();
  announce();
  noticeLate();
  grantBoot();
  measure();
  homeBoot();
  funnelBoot();
  FullText.boot(document);
  CommandChip.boot(document);
  draftsBoot();
  apply();
  drawTime();
  motion.asOf = ui.asOf;
  relayout(0);
  startTimers();
  if (settings.latitude === null) {
    load();
  }
