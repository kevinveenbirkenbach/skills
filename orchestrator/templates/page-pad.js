  const PAD_SEEN = "kvb-orchestrator.pad-seen";
  const PAD_FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';
  const PAD_SCROLLS = /^(auto|scroll)$/;
  const padView = {greeted: Boolean(stored(PAD_SEEN, false)), overlay: null};

  const ctxShown = () => Boolean(ctxMenu.node && !ctxMenu.node.hidden);

  /**
   * @returns {Array<Element>} the controls the D-pad can reach: focusable, drawn and outside a hidden or inert part.
   */
  function padFocusables() {
    return [...document.querySelectorAll(PAD_FOCUSABLE)].filter((node) => !node.closest("[hidden], [inert]") && node.getClientRects().length > 0);
  }

  /**
   * @param {string} key a D-pad button.
   * @returns {boolean} whether the focus moved to the nearest control that way (PadMap.nearest()), across the hub.
   */
  function padStep(key) {
    const nodes = padFocusables();
    const active = document.activeElement;
    const from = active instanceof Element && nodes.includes(active) ? active.getBoundingClientRect() : PadMap.origin(key, window.innerWidth, window.innerHeight);
    const index = PadMap.nearest(from, nodes.map((node) => node.getBoundingClientRect()), key);
    if (index < 0) {
      return false;
    }
    nodes[index].focus({preventScroll: true});
    nodes[index].scrollIntoView({block: "nearest", inline: "nearest"});
    return true;
  }

  /**
   * @param {string} key a pad button no shortcut took: A selects the focused control, a D-pad button moves the focus
   * (padStep()).
   */
  function padFallback(key) {
    const active = document.activeElement;
    if (key === "pad:A" && active instanceof HTMLElement && active !== document.body) {
      active.click();
    } else if (Object.hasOwn(PadMap.DIRECTIONS, key)) {
      padStep(key);
    }
  }

  /**
   * @returns {Element} what the left stick scrolls: the nearest scrolling ancestor of the focus, else the page.
   */
  function padScroller() {
    for (let node = document.activeElement; node instanceof Element && node !== document.body; node = node.parentElement) {
      if (node.scrollHeight > node.clientHeight && PAD_SCROLLS.test(getComputedStyle(node).overflowY)) {
        return node;
      }
    }
    return document.scrollingElement || document.documentElement;
  }

  /**
   * @param {object} pad a Gamepad in the standard mapping; its left stick scrolls a little every frame it is tilted.
   */
  function padSticks(pad) {
    const step = PadMap.scrollStep((pad.axes || [])[1] || 0);
    if (step) {
      padScroller().scrollBy({top: step});
    }
  }

  /**
   * @param {object} entry a Harbour entry of kind stage the pad pressed.
   * @returns {boolean} whether the Harbour picture took the entry's keyboard key, as if it were pressed on it.
   */
  function padStage(entry) {
    const stage = document.querySelector("#main .harbour-stage");
    const key = entry.keys.find((one) => !Keymap.isPad(one));
    if (!stage || !key) {
      return false;
    }
    stage.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
    return true;
  }

  function padMapClose() {
    if (padView.overlay) {
      padView.overlay.remove();
      padView.overlay = null;
    }
  }

  function padProfileLoad() {
    keyProfilesChange(KeyProfiles.toggle(keyProfiles(), "xbox360"), "Xbox 360 profile loaded");
    padMapClose();
  }

  /**
   * @returns {HTMLElement|null} the map of every pad button, shown once per browser the first time a pad connects; it
   * blocks no key and closes on the next pad press or its button. Null when this browser saw a pad before.
   */
  function padGreet() {
    if (padView.greeted) {
      return null;
    }
    padView.greeted = true;
    keep(PAD_SEEN, true);
    const loaded = keyProfiles().active.includes("xbox360");
    const map = PadMap.rows(loaded ? Shortcuts.all() : KeyProfiles.merge(keyActions(), KeyProfiles.SHIPPED.filter((one) => one.id === "xbox360")));
    padView.overlay = h("section", {class: "pad-map", role: "status", "aria-label": "Gamepad map"},
      h("h3", {class: "keys-title"}, "🎮 Gamepad connected"),
      h("dl", {class: "keys"}, map.map(([key, label]) => [h("dt", {}, h("kbd", {}, Shortcuts.shownKey(key))), h("dd", {}, label)])),
      h("p", {class: "muted"}, "D-pad: the nearest control that way · left stick scrolls · L3 opens the radial menu"),
      loaded ? null : h("button", {type: "button", class: "btn small soft pad-map-load", on: {click: padProfileLoad}}, "Load the Xbox 360 profile"),
      h("button", {type: "button", class: "btn small ghost pad-map-close", "aria-label": "Close the gamepad map", on: {click: padMapClose}}, icon("bi-x-lg")));
    document.body.append(padView.overlay);
    return padView.overlay;
  }
