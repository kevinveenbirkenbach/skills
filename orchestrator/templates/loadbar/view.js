(() => {
  "use strict";
  const TICK_MS = 1000;
  const view = {root: null, track: null, list: null, shown: false, pinned: false, timer: 0};

  const node = (tag, className, parent) => {
    const made = document.createElement(tag);
    made.className = className;
    if (parent) {
      parent.append(made);
    }
    return made;
  };

  const rowNode = (row) => {
    const item = node("li", `loadbar-row${row.open ? "" : " loadbar-done"}`);
    node("span", "loadbar-route", item).textContent = row.path;
    const seconds = node("span", "loadbar-secs", item);
    seconds.textContent = LoadBar.words(row.seconds * 1000);
    seconds.setAttribute("aria-hidden", "true");
    if (row.server) {
      node("span", "loadbar-server", item).textContent = row.server;
    }
    return item;
  };

  const listOpen = () => view.shown || view.pinned;

  function paint() {
    const rows = LoadBar.rows(Date.now());
    const busy = LoadBar.count() > 0;
    view.root.hidden = !busy && !(listOpen() && rows.length > 0);
    view.track.dataset.busy = busy ? "true" : "false";
    view.track.setAttribute("aria-valuetext", busy ? `${LoadBar.count()} requests open` : "idle");
    view.track.setAttribute("aria-busy", busy ? "true" : "false");
    view.list.hidden = !listOpen() || rows.length === 0;
    view.list.replaceChildren(...rows.map(rowNode));
    if (view.root.hidden && view.timer) {
      window.clearInterval(view.timer);
      view.timer = 0;
    } else if (!view.root.hidden && !view.timer) {
      view.timer = window.setInterval(paint, TICK_MS);
    }
  }

  function build() {
    view.root = node("div", "loadbar", document.body);
    view.root.hidden = true;
    view.track = node("div", "loadbar-track", view.root);
    view.track.setAttribute("role", "progressbar");
    view.track.setAttribute("aria-label", "Open requests");
    view.track.tabIndex = 0;
    node("span", "loadbar-fill", view.track);
    view.list = node("ul", "loadbar-list", view.root);
    view.list.setAttribute("aria-live", "polite");
    view.list.setAttribute("aria-label", "Open requests, slowest first");
    const show = (on) => () => {
      view.shown = on;
      paint();
    };
    view.root.addEventListener("mouseenter", show(true));
    view.root.addEventListener("mouseleave", show(false));
    view.track.addEventListener("focus", show(true));
    view.track.addEventListener("blur", () => {
      view.pinned = false;
      show(false)();
    });
    view.track.addEventListener("click", () => {
      view.pinned = !view.pinned;
      paint();
    });
    view.track.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        view.pinned = false;
        show(false)();
      }
    });
  }

  LoadBar.subscribe(() => {
    if (view.root === null) {
      if (!document.body) {
        return;
      }
      build();
    }
    paint();
  });
})();
