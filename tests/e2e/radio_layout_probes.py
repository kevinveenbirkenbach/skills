from __future__ import annotations

LAYOUT = """(async () => {@HELPERS@@PROBES@
  await ViewStore.update("home.pins", () => []);
  const spot = await openSpot();
  spot.querySelector('.radio-tabs [data-tab="all"]').click();
  await until(() => all(".radio-row .reader", spot).length > 20 && longRow(spot), 20000);
  await rest();
  window.scrollTo(0, 0);
  const cardOf = (node) => (node.parentElement && node.parentElement.closest(".radio-card")) || spot;
  const wider = all("*", spot).filter((node) => node.tagName !== "OPTION" && shown(node) && box(node).width > 0).filter((node) => {
    const own = box(node);
    const card = box(cardOf(node));
    return own.left < card.left - 1 || own.right > card.right + 1;
  }).map((node) => `${node.tagName}.${node.getAttribute("class")}`);
  const list = spot.querySelector(".radio-log");
  const listLook = getComputedStyle(list);
  const rows = all(".radio-row", spot);
  const lineHeight = parseFloat(getComputedStyle(rows[0].querySelector(".radio-line")).lineHeight);
  const lines = rows.map((row) => {
    const line = row.querySelector(".radio-line");
    const look = getComputedStyle(line);
    return {height: Math.round(box(row).height), nowrap: look.whiteSpace === "nowrap", ellipsis: look.textOverflow === "ellipsis", flat: line.scrollHeight <= line.clientHeight + 1 && row.scrollHeight <= row.clientHeight + 1, fits: row.scrollWidth <= row.clientWidth + 1 && box(row).right <= box(list).right + 1, width: line.clientWidth};
  });
  const long = longRow(spot).querySelector(".radio-line");
  const avatars = rows.filter((row) => row.querySelector(".reader")).map((row) => {
    const edge = box(row);
    const line = box(row.querySelector(".radio-line"));
    const faces = all(".reader .avatar", row).filter(shown).map(box);
    return {
      total: Number((row.querySelector(".readers").getAttribute("aria-label").match(/\\d+/) || ["0"])[0]),
      count: faces.length,
      more: all(".readers-more", row).filter(shown).map(text),
      inside: faces.every((face) => face.left >= edge.left - 1 && face.right <= edge.right + 1 && face.top >= edge.top - 1 && face.bottom <= edge.bottom + 1),
      after: faces.every((face) => face.left >= line.right - 1),
      stacked: faces.slice(1).every((face, index) => face.left < faces[index].right),
      sliver: faces.length ? Math.min(...faces.map((face, index) => (index + 1 < faces.length ? faces[index + 1].left : face.right) - face.left)) : null,
    };
  });
  const page = box(spot);
  const [speak, history] = ["radio-speak", "radio-log"].map((id) => box(spot.querySelector(`[data-panel="${id}"]`)));
  const menu = document.querySelector("#page-tools details.radio-device-menu");
  const bar = {inBar: Boolean(menu), closed: Boolean(menu) && !menu.open, inPage: Boolean(spot.querySelector('[data-panel="radio-device"]'))};
  const deviceBox = await radioDevice();
  await rest();
  const device = deviceBox ? deviceBox.querySelector('[data-panel="radio-device"]') : null;
  const knobs = all(".radio-knobs .knob-row", deviceBox).map((row) => Math.round(box(row.querySelector(".knob-label")).left));
  const fold = deviceBox ? deviceBox.querySelector("details.radio-station") : null;
  const owners = [spot, device, ...["radio-speak", "radio-log"].map((id) => spot.querySelector(`[data-panel="${id}"]`))].filter(Boolean);
  const pinnable = owners.map((owner) => [owner.dataset.panel, Boolean(Panels.targetOf(owner))]);
  const deviceView = {labels: [...new Set(knobs)].length, stations: [Boolean(fold), Boolean(fold && fold.open)], inside: Boolean(device) && box(device).left >= -1 && box(device).right <= innerWidth + 1, stars: all(".star, .star-row", deviceBox).length};
  menu.querySelector(":scope > summary").click();
  await rest();
  bar.reclosed = !menu.open;
  return {
    page: [document.documentElement.scrollWidth, innerWidth], tall: [document.documentElement.scrollHeight, innerHeight, Math.round(page.height)],
    wider, scrollers: scrollersIn(spot),
    list: {overflowY: listLook.overflowY, scrollbar: [listLook.scrollbarWidth, listLook.scrollbarColor], scrolls: list.scrollHeight > list.clientHeight + 1},
    main: getComputedStyle(document.getElementById("main")).scrollbarColor,
    heights: [...new Set(lines.map((line) => line.height))], lineHeight, rows: rows.length,
    single: lines.every((line) => line.nowrap && line.ellipsis && line.flat && line.fits),
    narrowest: Math.min(...lines.map((line) => line.width)),
    long: [long.scrollWidth > long.clientWidth, getComputedStyle(long).textOverflow],
    avatars: {rows: avatars.length, most: Math.max(...avatars.map((row) => row.count)), inside: avatars.every((row) => row.inside), after: avatars.every((row) => row.after), stacked: avatars.filter((row) => row.count > 1).every((row) => row.stacked)},
    folds: avatars.map((row) => [row.total, row.count, row.more]),
    sliver: Math.min(...avatars.map((row) => row.sliver)),
    order: {full: [speak, history].every((card) => Math.abs(card.width - page.width) <= 2 && Math.abs(card.left - page.left) <= 2), below: speak.bottom <= history.top + 1},
    bar, device: deviceView,
    pinnable, stars: all(".star, .star-row", spot).length,
  };
})()"""
POPUP = """(async () => {@HELPERS@@PROBES@
  const spot = document.querySelector("#main .radio-page");
  const copied = [];
  navigator.clipboard.writeText = (value) => {
    copied.push(value);
    return Promise.resolve();
  };
  const row = longRow(spot);
  row.scrollIntoView({block: "center"});
  await rest();
  const dialog = await openRow(row);
  if (!dialog) {
    return {error: "no popup"};
  }
  const card = dialog.querySelector(".popup-box");
  const fields = Object.fromEntries(all("dl.meta > div", card).map((pair) => [text(pair.querySelector("dt")), text(pair.querySelector("dd"))]));
  const readers = all(".popup-reader", card).map((item) => ({session: item.dataset.session, name: text(item.querySelector("strong")), time: text(item.querySelector(".muted")), acked: item.dataset.acked}));
  const copy = card.querySelector(".radio-copy");
  const said = card.querySelector(".radio-said");
  const heard = () => [copy.getAttribute("aria-label"), said ? text(said) : null];
  const region = said ? [said.getAttribute("role"), said.getAttribute("aria-live"), card.contains(said), shown(said) && box(said).width <= 1] : null;
  copy.click();
  const done = await until(() => (copy.dataset.copied === "true" ? text(copy) : null), 3000);
  const success = heard();
  const buttons = all(".radio-actions button", card).map(text);
  await until(() => copy.getAttribute("aria-label") === "Copy" && copy.dataset.copied === "", 4000);
  const reset = heard();
  navigator.clipboard.writeText = () => Promise.reject(new DOMException("Denied", "NotAllowedError"));
  copy.click();
  await until(() => copy.dataset.copied === "false", 3000);
  const failure = heard();
  return {
    open: dialog.open, title: text(card.querySelector(".popup-head h2")), fields, full: dialog.querySelector(".radio-full").textContent, readers,
    heading: text(card.querySelector("h3")), buttons, copied, shown: done, region, success, reset, failure,
    stray: [...card.childNodes].filter((node) => node.nodeType === 3).map((node) => node.textContent),
    inView: (() => {
      const edge = box(card);
      return edge.left >= 0 && edge.top >= 0 && edge.right <= innerWidth + 1 && edge.bottom <= innerHeight + 1;
    })(),
  };
})()"""
CLOSE_REPLY = """(async () => {@HELPERS@@PROBES@
  const spot = document.querySelector("#main .radio-page");
  (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await rest();
  const escaped = !popup().open;
  const dialog = await openRow(longRow(spot));
  const card = box(dialog.querySelector(".popup-box"));
  const x = card.left > 8 ? Math.floor(card.left / 2) : Math.ceil((card.right + document.documentElement.clientWidth) / 2);
  const hit = document.elementFromPoint(x, Math.round(innerHeight / 2));
  hit.click();
  await rest();
  const outside = [hit === popup(), !popup().open];
  await openRow(longRow(spot));
  all(".radio-actions button", popup()).find((button) => text(button) === "Reply").click();
  await rest();
  return {escaped, outside, reply: {open: popup().open, ...pick(spot)}};
})()"""
HOME = """(async () => {@HELPERS@@PROBES@
  const spot = await openSpot();
  const ownerOf = async (id) => (id === "radio" ? spot : id === "radio-device" ? (await radioDevice()).querySelector('[data-panel="radio-device"]') : spot.querySelector(`[data-panel="${id}"]`));
  const pressed = {};
  for (const id of @PARTS@) {
    pressed[id] = await pinByMenu(await ownerOf(id));
  }
  await until(() => (ViewStore.get("home.pins") || []).length === 4, 5000);
  const stored = (ViewStore.get("home.pins") || []).map((pin) => [`${pin.kind}:${pin.id}`, pin.w, pin.h]);
  await closeSpot();
  location.hash = "#home";
  await screenShown(8000);
  await until(() => @PARTS@.every((id) => tile(id)) && tile("radio-log").querySelector(".radio-row") && tile("radio").querySelector(".radio-row"), 10000);
  await rest();
  const measure = () => Object.fromEntries(@PARTS@.map((id) => {
    const body = tile(id).querySelector(".home-body");
    const list = tile(id).querySelector(".radio-log");
    const edge = box(body);
    const rows = list ? all(".radio-row", list).filter((row) => box(row).top >= box(list).top - 1 && box(row).bottom <= box(list).bottom + 1).length : null;
    return [id, {scrollers: scrollersIn(tile(id)), rows, inside: list ? box(list).bottom <= edge.bottom + 1 && box(list).top >= edge.top - 1 : null, filled: Math.abs(box(tile(id).querySelector(".radio-home")).height - body.clientHeight + parseFloat(getComputedStyle(body).paddingTop) + parseFloat(getComputedStyle(body).paddingBottom)) <= 2}];
  }));
  const fresh = measure();
  const whole = tile("radio");
  const active = whole.querySelector('.radio-modes button[aria-pressed="true"]');
  const opens = Boolean(active && active.querySelector(".mode-caret"));
  if (opens) {
    active.click();
    await rest();
  }
  const menu = whole.querySelector(".radio-mode-menu:not([hidden])");
  const cancel = whole.querySelector("form.composer .mayday-toggle");
  const tools = {
    menu: opens ? [active.getAttribute("aria-expanded"), Boolean(menu), menu ? box(menu).bottom <= box(whole).bottom + 1 : null] : null,
    cancel: cancel ? [cancel.getAttribute("aria-pressed"), cancel.title] : null,
  };
  if (opens) {
    active.click();
  }
  const content = {
    tiles: all("#main .home-tile").map((node) => node.dataset.pin),
    radio: [".radio-device", ".radio-speak", ".radio-logbox"].map((selector) => Boolean(tile("radio").querySelector(selector))),
    device: [text(tile("radio-device").querySelector('[data-field="mode"]')), all(".radio-knobs input[type=range]", tile("radio-device")).length],
    speak: [Boolean(tile("radio-speak").querySelector("form.composer textarea")), tile("radio-speak").querySelectorAll("form.composer select option").length > 0],
    log: [tile("radio-log").querySelectorAll(".radio-row").length, tile("radio").querySelectorAll(".radio-row").length],
    gone: all("#main .home-tile.gone").length,
    stars: all("#main .star, #main .star-row").length,
    ids: all("#main .home-tile .home-body [id]").map((node) => node.id).filter((id) => !id.startsWith("mic-field-")),
  };
  const count = (id) => tile(id).querySelectorAll(".radio-row").length;
  const before = [count("radio-log"), count("radio")];
  await fetch("/api/voice/@LIVE@", {cache: "no-store"});
  window.dispatchEvent(new Event("focus"));
  const first = (id) => text(tile(id).querySelector(".radio-row .radio-line"));
  const live = await until(() => (count("radio-log") > before[0] && count("radio") > before[1] && first("radio-log").startsWith("live row") ? [first("radio-log"), first("radio")] : null), 20000);
  tile("radio-device").querySelector('.radio-modes button[data-mode="quiet"]').click();
  await rest();
  const mode = [text(tile("radio").querySelector('[data-field="mode"]')), text(tile("radio-device").querySelector('[data-field="mode"]'))];
  tile("radio-device").querySelector('.radio-modes button[data-mode="auto"]').click();
  await rest();
  const sizes = @SIZES@;
  await ViewStore.update("home.pins", (pins) => (pins || []).map((pin) => ({...pin, w: sizes[pin.id][0], h: sizes[pin.id][1]})));
  await until(() => @PARTS@.every((id) => tile(id).dataset.w === String(sizes[id][0]) && tile(id).dataset.h === String(sizes[id][1])), 5000);
  await rest();
  const resized = measure();
  window.scrollTo(0, 0);
  return {pressed, stored, fresh, resized, tools, content, live, mode, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
FIT = """(async () => {@HELPERS@@PROBES@
  await ViewStore.update("home.pins", () => []);
  const spot = await openSpot();
  await until(() => spot.querySelector(".radio-row"), 8000);
  await rest();
  const list = spot.querySelector(".radio-log");
  const result = {
    tall: document.documentElement.scrollHeight > innerHeight, wide: document.documentElement.scrollWidth > innerWidth + 1,
    height: innerHeight, scrollers: scrollersIn(spot),
    list: list.clientHeight, speak: (() => {
      const card = spot.querySelector(".radio-speak");
      return card.scrollHeight <= card.clientHeight + 1;
    })(),
  };
  location.hash = "#agents/orbit";
  await screenShown(8000);
  await rest();
  const after = document.querySelector("#main .stage svg");
  result.closed = {
    boxes: all("#main .radio-page").length, menu: Boolean(document.querySelector("#page-tools details.radio-device-menu")),
    tall: document.documentElement.scrollHeight > innerHeight, stage: after ? Math.round(box(after).height) : 0,
  };
  return result;
})()"""
SPOT = """(async () => {@HELPERS@@PROBES@@SPEAKING@
  await ViewStore.update("home.pins", () => []);
  const spot = await openSpot();
  const menu = await until(() => document.querySelector("#page-tools details.radio-device-menu"), 8000);
  const deviceBox = menu.querySelector(".radio-device-box");
  await until(() => spot.querySelector(".radio-row") && deviceBox.querySelectorAll(".station").length === 3, 8000);
  await settle();
  await rest();
  window.scrollTo(0, 0);
  const setMenu = async (open) => {
    if (menu.open !== open) {
      menu.querySelector(":scope > summary").click();
      await until(() => menu.open === open, 2000);
      await rest();
    }
  };
  const fits = (node) => node.scrollHeight <= node.clientHeight + 1;
  const list = spot.querySelector(".radio-log");
  const fold = deviceBox.querySelector("details.radio-station");
  const form = spot.querySelector(".radio-speak form.composer");
  const note = form.querySelector(".voice-note");
  const display = deviceBox.querySelector(".radio-caption");
  const named = (node) => node.getAttribute("aria-label") || text(node) || node.getAttribute("title") || `${node.tagName}.${node.getAttribute("class")}`;
  const blocked = () => {
    const root = menu.open ? deviceBox : spot;
    const layer = root.querySelector(".radio-station[open] > .station-body");
    const marks = menu.open ? [root.querySelector(".radio-lamp"), root.querySelector('[data-field="cpu"]'), root.querySelector(".radio-device .group-title")] : [];
    const folded = (node) => Boolean(node.closest("details:not([open])")) && !node.closest("summary");
    const found = [];
    for (const node of [...all('button, input, select, textarea, summary, audio, [role="tab"]', root), ...marks].filter((item) => item && shown(item) && !folded(item) && box(item).width > 0 && box(item).height > 0)) {
      window.scrollTo(0, 0);
      (list.contains(node) ? list : node).scrollIntoView({block: "nearest"});
      const edge = box(node);
      const [x, y] = [edge.left + edge.width / 2, edge.top + edge.height / 2];
      const hit = document.elementFromPoint(x, y);
      const clip = list.parentElement.closest("main") ? box(list.parentElement.closest("main")) : {top: 0, bottom: innerHeight};
      const [seenTop, seenBottom] = [Math.max(box(list).top, clip.top), Math.min(box(list).bottom, clip.bottom)];
      if (!(list.contains(node) && (y <= seenTop || y >= seenBottom)) && !(hit === node || node.contains(hit) || (layer && hit && layer.contains(hit) && !layer.contains(node)))) {
        const under = document.elementsFromPoint(x, y).slice(0, 4).map((item) => `${item.tagName}.${item.getAttribute("class")}`).join(" > ");
        found.push(`${named(node)} <- ${hit ? `${hit.tagName}.${hit.getAttribute("class")}#${hit.id}` : "null"} at ${Math.round(x)},${Math.round(y)} list ${Math.round(box(list).top)}-${Math.round(box(list).bottom)} stack ${under}`);
      }
    }
    window.scrollTo(0, 0);
    return found;
  };
  const stack = () => {
    const card = spot.querySelector(".radio-logbox");
    const head = [card.querySelector(".radio-tabs"), card.querySelector('input[type="search"]')].map(box);
    const chips = all(".chip-select, .radio-filters > button", card).map(box);
    return {head: Math.round(Math.max(...head.map((edge) => edge.bottom))), chips: [Math.round(Math.min(...chips.map((edge) => edge.top))), Math.round(Math.max(...chips.map((edge) => edge.bottom)))], list: Math.round(box(list).top)};
  };
  const measure = () => {
    window.scrollTo(0, 0);
    const page = box(spot);
    const [speak, history] = ["radio-speak", "radio-log"].map((id) => box(spot.querySelector(`[data-panel="${id}"]`)));
    const layer = deviceBox.getBoundingClientRect();
    return {
      page: [document.documentElement.scrollWidth, document.documentElement.scrollHeight, innerWidth, innerHeight],
      scrollers: scrollersIn(spot), cards: [fits(spot.querySelector(".radio-speak"))],
      stack: stack(),
      list: list.clientHeight, rows: all(".radio-row", list).filter((row) => box(row).top >= box(list).top - 1 && box(row).bottom <= box(list).bottom + 1).length,
      order: [speak, history].every((card) => Math.abs(card.width - page.width) <= 2) && speak.bottom <= history.top + 1,
      menu: menu.open ? {inside: layer.left >= -1 && layer.right <= innerWidth + 1 && layer.top >= -1 && layer.bottom <= innerHeight + 1} : null,
      active: {stations: fold.open ? all(".station", fold).filter(shown).length : 0, voice: !note.hidden && shown(note), speech: !display.hidden && shown(display)},
      blocked: blocked(),
      banner: (() => {
        const node = document.getElementById("mayday");
        if (node.hidden || !shown(node)) {
          return null;
        }
        const words = node.querySelector(".text");
        const cancel = node.querySelector("button");
        const edge = box(cancel);
        const hit = document.elementFromPoint(edge.left + edge.width / 2, edge.top + edge.height / 2);
        return {height: Math.round(box(node).height), title: words.title, full: words.textContent, cut: words.scrollWidth > words.clientWidth + 1, cancel: Boolean(hit && cancel.contains(hit))};
      })(),
      channel: (() => {
        const select = form.querySelector(".composer-grid select");
        const twin = select.cloneNode(true);
        twin.style.cssText = "position: absolute; visibility: hidden; width: max-content; min-width: 0;";
        select.after(twin);
        const need = box(twin).width;
        twin.remove();
        return [Math.round(box(select).width), Math.round(need)];
      })(),
      play: [note.querySelector(".voice-play"), note.querySelector("audio")].filter((node) => node && shown(node) && box(node).width > 0).map((node) => [node.tagName, Math.round(box(node).width), Math.round(box(node).height)]),
      line: (() => {
        const node = display.querySelector(".caption-line");
        return node && shown(node) ? [Math.round(node.clientWidth), text(node).length] : null;
      })(),
      rem: parseFloat(getComputedStyle(document.documentElement).fontSize),
    };
  };
  const wanted = @STATES@;
  const states = {};
  for (const name of wanted.filter((state) => state === "idle" || state.startsWith("mayday"))) {
    states[name] = measure();
  }
  if (wanted.includes("stations")) {
    await setMenu(true);
    const summary = fold.querySelector("summary");
    summary.focus();
    summary.click();
    await rest();
    states.stations = measure();
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
    await rest();
    states.stations.closed = [fold.open, document.activeElement === summary];
    await setMenu(false);
  }
  if (wanted.includes("voice")) {
    const ptt = form.querySelector('button[type="submit"].ptt');
    const [channel, recipient] = all("select", form);
    const kept = channel.value;
    channel.value = "call";
    channel.dispatchEvent(new Event("change", {bubbles: true}));
    recipient.value = "";
    const point = (kind) => ptt.dispatchEvent(new PointerEvent(kind, {bubbles: true, cancelable: true, button: 0, pointerId: 7, pointerType: "mouse"}));
    point("pointerdown");
    await until(() => text(form.querySelector(".composer-status")).startsWith("Recording"), 12000);
    await need("two recorded seconds", () => Number((/^Recording \\d+:(\\d\\d) /.exec(text(form.querySelector(".composer-status"))) || [])[1]) >= 2);
    point("pointerup");
    ptt.click();
    const heard = await until(() => !note.hidden && note.querySelector("audio") && form.querySelector("textarea").value, 30000);
    channel.value = kept;
    channel.dispatchEvent(new Event("change", {bubbles: true}));
    await rest();
    states.voice = {...measure(), heard: Boolean(heard)};
    const toggle = note.querySelector(".voice-play");
    if (toggle && shown(toggle)) {
      toggle.click();
      states.voice.played = Boolean(await until(() => !note.querySelector("audio").paused && toggle.getAttribute("aria-label") === "Pause voice message", 4000));
      toggle.click();
      states.voice.paused = Boolean(await until(() => note.querySelector("audio").paused && toggle.getAttribute("aria-label") === "Play voice message", 4000));
    }
    const trash = all("button", note).find((button) => button.getAttribute("aria-label") === "Remove recording");
    if (trash) {
      trash.click();
    }
    await rest();
  }
  if (wanted.includes("speech")) {
    const found = await cue("@CUE@");
    await e2eWaits.restWithin(3000);
    states.speech = {...measure(), who: found && !found.error ? found.who : found};
    const stop = display.querySelector('button[aria-label="Stop speaking"]');
    if (stop) {
      stop.click();
    }
    await until(() => display.hidden, 8000);
    await setMenu(false);
  }
  return states;
})()"""
