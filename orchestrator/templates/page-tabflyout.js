  const FLYOUT_OPEN_MS = 120;
  const FLYOUT_CLOSE_MS = 250;
  const FLYOUT_PRESS_MS = 500;
  const FLYOUT_EDGE = 8;
  const FLYOUT_ROW_KEYS = {ArrowLeft: -1, ArrowRight: 1};

  /**
   * @param {string} tab a tab id of Nav.TABS.
   * @param {Object} entry a leaf of Nav.subViews(tab, ...).
   * Opens the sub-view: a Controls leaf switches in place while Controls shows, a Stream view sets its filter, any
   * other goes to its screen and view.
   */
  function openSubView(tab, entry) {
    if (tab === "rules" && controlsPick(entry.path)) {
      return;
    }
    if (entry.filter) {
      useView(entry.filter);
      return;
    }
    go(entry.screen, entry.view);
  }

  /**
   * @param {string} tab a tab id with sub-views.
   * @returns {string} the path of its sub-view the page shows, "" while another tab shows.
   */
  function shownSubView(tab) {
    if (tab === "stream") {
      return ui.screen === "stream" ? filter.view : ui.screen === AUDIT_VIEW[0] ? AUDIT_VIEW[0] : "";
    }
    if (tab === "rules") {
      return ui.screen === "rules" ? firewall.tab : "";
    }
    const [home, pane] = Nav.PANES[ui.screen] || [];
    return ui.screen === tab ? ui.views[tab] || "" : home === tab ? pane : "";
  }

  function placeFlyout(flyout) {
    flyout.style.left = "0px";
    const box = flyout.getBoundingClientRect();
    const over = box.right - (window.innerWidth - FLYOUT_EDGE);
    const left = over > 0 ? Math.max(-over, FLYOUT_EDGE - box.left) : 0;
    flyout.style.left = `${left}px`;
    flyout.setAttribute("data-shifted", String(left !== 0));
  }

  const flyoutButtons = (node) => [...node.querySelectorAll("button[data-sub-view]")];
  const flyoutRowsOf = (flyout) => [...flyout.querySelectorAll(".tab-row")];
  const flyoutMark = (entry, current, shown) => (entry.path === shown ? "page" : entry.id === current ? "true" : "false");

  function flyoutRowLabel(tab, above) {
    if (!above) {
      return "views";
    }
    const parent = above.split("/").slice(0, -1).join("/") || null;
    return Nav.subViews(tab, parent).find((entry) => entry.path === above).label;
  }

  /**
   * @param {HTMLElement} group a tab group with a flyout.
   * @param {Object} row a row of Nav.trail(): above, current and entries.
   * @param {number} depth the row's index, 0 for the tab's first level.
   * @returns {HTMLElement} the attached row: one icon button per entry, named by aria-label and data-tip only;
   * aria-current is page on the shown leaf and true on its ancestors, aria-expanded tells whether an entry with
   * children has its row open below.
   */
  function flyoutRow(group, row, depth) {
    const tab = group.dataset.flyout;
    const shown = shownSubView(tab);
    return h("div", {class: "tab-row", role: "group", "data-depth": depth + 2, "data-above": row.above, "aria-label": flyoutRowLabel(tab, row.above)},
      row.entries.map((entry) => h("button", {
        type: "button", class: "icon-only", id: `sub-${tab}-${entry.path.split("/").join("-")}`, "data-sub-view": entry.path, "data-route": entry.route, "data-leaf": String(entry.leaf),
        "aria-current": flyoutMark(entry, row.current, shown), "aria-expanded": entry.leaf ? null : String(entry.id === row.current), "aria-label": entry.label, "data-tip": entry.label,
        on: {click: () => pickSubView(group, entry, depth)},
      }, icon(entry.icon))));
  }

  /**
   * @param {HTMLElement} group a tab group with a flyout.
   * @param {string} view the sub-view path the rows lead to.
   * Draws the flyout anew as the attached rows from the first level down to the view, the breadcrumb of where it is.
   */
  function flyoutRows(group, view) {
    group.querySelector(".tab-flyout").replaceChildren(...Nav.trail(group.dataset.flyout, view).map((row, depth) => flyoutRow(group, row, depth)));
  }

  /**
   * @param {HTMLElement} group a tab group with a flyout.
   * @param {Object} entry the picked entry of Nav.subViews().
   * @param {number} depth the index of its row.
   * A leaf closes the flyout and opens; an entry with children keeps the rows above, marks itself and attaches the row
   * of its children below, up to Nav.MAX_DEPTH levels.
   */
  function pickSubView(group, entry, depth) {
    if (entry.leaf) {
      showFlyout(group, false);
      openSubView(group.dataset.flyout, entry);
      return;
    }
    const flyout = group.querySelector(".tab-flyout");
    const rows = flyoutRowsOf(flyout);
    rows.slice(depth + 1).forEach((row) => row.remove());
    const tab = group.dataset.flyout;
    const shown = shownSubView(tab);
    for (const button of flyoutButtons(rows[depth])) {
      const path = button.dataset.subView;
      button.setAttribute("aria-current", flyoutMark({path, id: path.split("/").pop()}, entry.id, shown));
      if (button.dataset.leaf === "false") {
        button.setAttribute("aria-expanded", String(path === entry.path));
      }
    }
    const below = Nav.trail(tab, entry.path)[depth + 1];
    if (below) {
      flyout.append(flyoutRow(group, below, depth + 1));
    }
  }

  /**
   * @param {HTMLElement} group a tab group with a flyout.
   * @param {boolean} open whether the flyout shows; opening draws the rows down to the shown sub-view and keeps the
   * flyout inside the window.
   */
  function showFlyout(group, open) {
    window.clearTimeout(group.flyoutTimer);
    const flyout = group.querySelector(".tab-flyout");
    if (flyout.hidden !== open) {
      return;
    }
    if (open) {
      flyoutRows(group, shownSubView(group.dataset.flyout));
    }
    flyout.hidden = !open;
    group.querySelector(".tab-button").setAttribute("aria-expanded", String(open));
    if (open) {
      placeFlyout(flyout);
    }
  }

  function flyoutLater(group, open, ms) {
    window.clearTimeout(group.flyoutTimer);
    group.flyoutTimer = window.setTimeout(() => showFlyout(group, open), ms);
  }

  const keyFocus = (group) => group.contains(document.activeElement) && document.activeElement.matches(":focus-visible");
  const flyoutPicked = (row) => {
    const buttons = flyoutButtons(row);
    return buttons.find((button) => button.getAttribute("aria-current") !== "false") || buttons[0];
  };

  /**
   * @param {HTMLElement} group a tab group with a flyout.
   * @param {string} key the pressed key.
   * @returns {boolean} whether the key moved the focus: Arrow Down on the tab opens the flyout at its first row, Left
   * and Right step through a row and wrap, Down goes to the row below (attaching it for an entry with children) and Up
   * to the row above or back to the tab.
   */
  function flyoutStep(group, key) {
    const head = group.querySelector(".tab-button");
    const flyout = group.querySelector(".tab-flyout");
    const at = document.activeElement;
    if (at === head) {
      if (key !== "ArrowDown") {
        return false;
      }
      showFlyout(group, true);
      const first = flyout.querySelector(".tab-row");
      if (first) {
        flyoutPicked(first).focus();
      }
      return Boolean(first);
    }
    const rows = flyoutRowsOf(flyout);
    const depth = rows.findIndex((row) => row.contains(at));
    if (depth < 0) {
      return false;
    }
    if (Object.hasOwn(FLYOUT_ROW_KEYS, key)) {
      const buttons = flyoutButtons(rows[depth]);
      buttons[(buttons.indexOf(at) + FLYOUT_ROW_KEYS[key] + buttons.length) % buttons.length].focus();
      return true;
    }
    if (key === "ArrowUp") {
      (depth ? flyoutPicked(rows[depth - 1]) : head).focus();
      return true;
    }
    if (key !== "ArrowDown") {
      return false;
    }
    if (at.dataset.leaf === "false" && at.getAttribute("aria-expanded") !== "true") {
      at.click();
    }
    const below = flyoutRowsOf(flyout)[depth + 1];
    if (below) {
      flyoutPicked(below).focus();
    }
    return Boolean(below);
  }

  /**
   * @param {HTMLElement} group a tab group with a flyout.
   * A mouse or pen over the group or a keyboard focus in it opens the flyout, leaving both closes it; on touch a tap
   * opens the tab and a long-press of FLYOUT_PRESS_MS opens the flyout instead; the arrows move through the rows
   * (flyoutStep()), Enter opens the focused entry and Escape closes the flyout.
   */
  function flyoutWatch(group) {
    const button = group.querySelector(".tab-button");
    group.addEventListener("pointerenter", (event) => {
      if (event.pointerType !== "touch") {
        flyoutLater(group, true, FLYOUT_OPEN_MS);
      }
    });
    group.addEventListener("pointerleave", (event) => {
      if (event.pointerType !== "touch" && !keyFocus(group)) {
        flyoutLater(group, false, FLYOUT_CLOSE_MS);
      }
    });
    group.addEventListener("focusin", () => {
      if (keyFocus(group)) {
        flyoutLater(group, true, 0);
      }
    });
    group.addEventListener("focusout", (event) => {
      if (!group.contains(event.relatedTarget) && !group.matches(":hover")) {
        flyoutLater(group, false, 0);
      }
    });
    group.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !group.querySelector(".tab-flyout").hidden) {
        event.preventDefault();
        button.focus();
        showFlyout(group, false);
        return;
      }
      if (flyoutStep(group, event.key)) {
        event.preventDefault();
        event.stopPropagation();
      }
    });
    button.addEventListener("pointerdown", (event) => {
      group.pressed = false;
      if (event.pointerType === "touch") {
        window.clearTimeout(group.pressTimer);
        group.pressTimer = window.setTimeout(() => {
          group.pressed = true;
          showFlyout(group, true);
        }, FLYOUT_PRESS_MS);
      }
    });
    for (const end of ["pointerup", "pointercancel", "pointerleave"]) {
      button.addEventListener(end, () => window.clearTimeout(group.pressTimer));
    }
    button.addEventListener("click", (event) => {
      if (group.pressed) {
        group.pressed = false;
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, {capture: true});
    button.addEventListener("contextmenu", (event) => {
      if (group.pressed) {
        event.preventDefault();
        event.stopPropagation();
      }
    });
  }

  /**
   * @param {string} tab a tab id of Nav.TABS.
   * @param {string} label its name.
   * @param {HTMLElement|HTMLElement[]} button its tab button, for Tasks with the badge link after it.
   * @returns {HTMLElement} the tab group: the button and, for a tab with sub-views, their flyout under it (253): the
   * tab grows into attached rows of icon buttons, one row per level down to the shown sub-view.
   */
  function tabGroup(tab, label, button) {
    if (!Nav.subViews(tab).length) {
      return h("div", {class: "tab-group"}, button);
    }
    const group = h("div", {class: "tab-group", "data-flyout": tab}, button);
    group.append(h("div", {class: "tab-flyout", id: `flyout-${tab}`, role: "group", "aria-label": `${label} views`, hidden: true}));
    flyoutRows(group, "");
    group.querySelector(".tab-button").setAttribute("aria-expanded", "false");
    flyoutWatch(group);
    return group;
  }

  document.addEventListener("pointerdown", (event) => {
    for (const group of document.querySelectorAll(".tab-group[data-flyout]")) {
      if (!group.contains(event.target)) {
        showFlyout(group, false);
      }
    }
  }, true);
