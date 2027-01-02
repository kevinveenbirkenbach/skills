  function openStripSheet() {
    const fields = document.getElementById("strip-fields");
    const strip = document.getElementById("strip");
    openSheet("Status", [], false);
    const box = document.querySelector("#sheet > .sheet-box");
    box.classList.add("strip-sheet");
    box.querySelector(".sheet-body").append(fields);
    unfoldStrip();
    onSheetLeave(() => {
      strip.append(fields);
      fitDock();
    });
  }

  /**
   * @param {string} page the screen the eye belongs to, such as "match", kept as data-page.
   * @param {Object} on {reveal: (reveal: boolean) => void, only: (only: boolean) => void}: what a click on the eye
   * (every card shows while the filters stay set, or the filtered deck again, 266) and on the count (only the hidden
   * cards, or every card again) ask of the page; each ends the other view.
   * @param {Object} [countAttrs] more attributes of the count, such as the data-shortcut of a keyAttrs().
   * @returns {Object} root: the hidden eye of 221 for PageBar.hidden(), the eye and its count; paint(hidden, only,
   * filtered, revealed) draws HiddenEye.look() for the cards hidden by hand and by the filters, and a click runs what
   * HiddenEye.click() asks for.
   */
  function hiddenEye(page, on, countAttrs = {}) {
    const view = {hidden: 0, only: false, filtered: 0, revealed: false};
    const press = (target) => (event) => {
      event.stopPropagation();
      const next = HiddenEye.click(target, view.hidden, view.only, view.filtered, view.revealed);
      if (target === HiddenEye.EYE && next.reveal !== view.revealed) {
        on.reveal(next.reveal);
      } else if (target === HiddenEye.COUNT && next.only !== view.only) {
        on.only(next.only);
      }
    };
    const eye = h("button", {type: "button", class: "btn small ghost icon-only hidden-eye-reset", on: {click: press(HiddenEye.EYE)}});
    const count = h("button", {type: "button", class: "btn small ghost hidden-eye-count", ...countAttrs, hidden: true, on: {click: press(HiddenEye.COUNT)}});
    const root = h("span", {class: "hidden-eye", role: "group", "aria-label": "Hidden cards", "data-page": page}, eye, count);
    const paint = (hidden, only, filtered, revealed) => {
      const look = HiddenEye.look(hidden, only, filtered, revealed);
      Object.assign(view, {hidden, filtered, only: look.pressed, revealed: look.revealed});
      root.dataset.state = look.name;
      eye.replaceChildren(icon(look.icon));
      eye.title = look.tip;
      eye.setAttribute("aria-label", look.label);
      eye.setAttribute("aria-disabled", String(look.name === "none"));
      eye.setAttribute("aria-pressed", String(look.revealed));
      count.hidden = !look.count;
      count.textContent = look.count;
      count.title = look.tip;
      count.setAttribute("aria-label", look.countLabel || look.label);
      count.setAttribute("aria-pressed", String(look.pressed));
    };
    paint(0, false, 0, false);
    return {root, paint};
  }

  const toolFolds = new WeakMap();

  /**
   * @param {Element} bar the page toolbar in the bottom bar.
   * @returns {Object} its "+N" menu, the menu box and the count of the menu, and marks: [tool, comment] for every tool
   * folded into the box, the comment keeping the tool's place in the row.
   */
  function toolFoldOf(bar) {
    if (!toolFolds.has(bar)) {
      const box = h("div", {class: "menu-box tool-more-box", role: "group", "aria-label": "More tools"});
      const count = h("span", {class: "tool-more-count"});
      const menu = h("details", {class: "menu tool-more", hidden: true, on: {toggle: () => menu.open && placeMenuBox(menu, box)}},
        h("summary", {"aria-label": "More tools", "data-tip": "More tools: the ones the bar has no room for"}, icon("bi-three-dots"), count), box);
      toolFolds.set(bar, {menu, box, count, marks: []});
    }
    return toolFolds.get(bar);
  }

  /**
   * @param {Element} bar the page toolbar in the bottom bar.
   * @param {Element[]} nodes its tools and its "+N" menu.
   * @returns {boolean} whether those of nodes still shown in bar spill past its width or wrap to a second row.
   */
  function toolsSpill(bar, nodes) {
    const boxes = nodes.filter((node) => node.parentElement === bar && node.getClientRects().length).map((node) => node.getBoundingClientRect()).filter((box) => box.height > 1);
    const bottom = Math.min(...boxes.map((box) => box.bottom));
    return bar.scrollWidth > bar.clientWidth + 1 || boxes.some((box) => box.top >= bottom - 1);
  }

  /**
   * @returns {Object|null} the page toolbar of the bottom bar with every folded tool back in its place: {bar, fold,
   * tools, spills}, tools those that may fold, a tool taking a row of its own such as the filter tokens left out, and
   * spills() whether the shown ones leave the one row; null without a toolbar or while one of its menus is open.
   */
  function unfoldTools() {
    const bar = document.querySelector("#page-tools > .box-head");
    if (!bar || bar.querySelector("details[open]")) {
      return null;
    }
    const fold = toolFoldOf(bar);
    fold.marks.forEach(([node, mark]) => mark.replaceWith(node));
    fold.marks = [];
    fold.menu.hidden = true;
    const tools = [...bar.children].filter((node) => node !== fold.menu && node.getClientRects().length && getComputedStyle(node).flexBasis !== "100%");
    return {bar, fold, tools, spills: () => !stripNarrow.matches && tools.length > 0 && toolsSpill(bar, [...tools, fold.menu])};
  }

  /**
   * @param {Object} row an unfoldTools() result.
   */
  function foldTools(row) {
    const {menu, box, count} = row.fold;
    const folded = stripNarrow.matches || !row.tools.length ? 0 : PageBar.foldTail(row.tools, row.spills, (node, total) => {
      if (total === 1) {
        node.after(menu);
      }
      const mark = document.createComment("");
      node.replaceWith(mark);
      box.prepend(node);
      row.fold.marks.push([node, mark]);
      menu.hidden = false;
      count.textContent = `+${total}`;
    }, 1);
    if (!folded) {
      vanish(menu);
    }
  }

  function fitDock() {
    const active = document.activeElement;
    const row = unfoldTools();
    const spills = row ? row.spills : () => false;
    const docked = foldStrip(spills);
    if (row) {
      foldTools(row);
    }
    if (docked) {
      crowdStrip(spills);
    }
    if (row && active && active !== document.activeElement && row.bar.contains(active)) {
      const shut = active.closest("details:not([open])");
      (shut ? shut.querySelector(":scope > summary") : active).focus({preventScroll: true});
    }
    document.querySelectorAll("#dock details.menu[open]").forEach(menuInside);
  }

  function frameBoot() {
    const tools = document.getElementById("page-tools");
    const refit = new ResizeObserver(() => window.requestAnimationFrame(fitDock));
    [tools, document.getElementById("strip-fields")].forEach((band) => refit.observe(band));
    tools.addEventListener("toggle", (event) => !event.target.open && window.requestAnimationFrame(fitDock), true);
    PageBar.attach(PageBar.TOOLS, document.getElementById("page-tools"));
    PageBar.attach(PageBar.HIDDEN, document.getElementById("page-hidden"));
    document.getElementById("strip-dot").addEventListener("click", openStripSheet);
  }
