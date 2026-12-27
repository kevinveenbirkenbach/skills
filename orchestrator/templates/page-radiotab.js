  const radioTab = {parts: null, focus: false};

  /**
   * @returns {Object} the one Radio tab (252), built on first use and kept, so a draft survives a switch of tabs:
   * speak and history, its cards; device, the faceplate card inside menu, the device menu; root, the page; tools, its
   * toolbar in the bottom bar.
   */
  function radioTabParts() {
    if (!radioTab.parts) {
      const [speak, history, device] = [speakCard(), historyCard(), deviceCard()];
      const box = h("div", {class: "menu-box radio-device-box"}, device.root);
      const menu = h("details", {class: "radio-device-menu"},
        h("summary", {class: "btn small ghost icon-only", id: "radio-device-open", ...named("Device", "Device: modes, knobs, notifications and the internet radio")}, icon("bi-boombox")), box);
      menu.addEventListener("toggle", () => {
        if (menu.open) {
          placeMenuBox(menu, box);
          placeStations();
        }
      });
      new ResizeObserver(() => window.requestAnimationFrame(() => {
        if (menu.open) {
          placeMenuBox(menu, box);
          placeStations();
        }
      })).observe(device.root);
      radioTab.parts = {speak, history, device, menu,
        root: h("div", {class: "radio-page", "data-panel": "radio", "aria-label": "Radio"}, speak.root, history.root),
        tools: h("div", {class: "toolbar radio-tools", role: "toolbar", "aria-label": "Radio"}, menu)};
    }
    return radioTab.parts;
  }

  /**
   * @returns {HTMLElement} the Radio tab (252): the Speak card at full width, the History card below it, no frame and
   * no heading of its own; the device menu sits in its toolbar in the bottom bar.
   */
  function radioScreen() {
    const parts = radioTabParts();
    if (radioTab.focus) {
      radioTab.focus = false;
      window.setTimeout(() => parts.speak.text.focus(), 0);
    }
    return h("div", {class: "radio-tab"}, PageBar.tools("radio", parts.tools), parts.root);
  }

  function openRadio() {
    const {speak} = radioTabParts();
    if (ui.screen === "radio") {
      speak.text.focus();
      return;
    }
    radioTab.focus = true;
    go("radio", null);
  }
