from __future__ import annotations

import contextlib
import http.server

from hub_e2e_kit import FITS, HELPERS, OVERLAP

SPEAKING = """
  const caption = () => {
    const node = document.querySelector("details.radio-device-menu[open] .radio-caption");
    return node && !node.hidden ? node : null;
  };
  const deviceOpen = async () => {
    if (location.hash !== "#radio") {
      location.hash = "#radio";
    }
    const menu = await until(() => document.querySelector("#page-tools details.radio-device-menu"), 8000);
    if (menu && !menu.open) {
      menu.querySelector(":scope > summary").click();
      await sleep(150);
    }
    return menu;
  };
  const ring = (box) => getComputedStyle(box.querySelector(".speaker-face"), "::after").animationName;
  const mouth = (art) => (art ? [art.classList.contains("speaking"), getComputedStyle(art.querySelector(".mouth")).animationName] : null);
  const faces = () => ({
    speaking: mouth(document.querySelector('details.radio-device-menu .radio-caption .avatar[data-face="s2"]')),
    silent: mouth(document.querySelector('.avatar[data-face]:not([data-face="s2"]):has(.mouth)')),
    keys: [...new Set(all(".avatar.speaking").map((art) => art.dataset.face))],
  });
  const cue = async (word) => {
    await deviceOpen();
    await fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: word, voice: ""}), cache: "no-store"});
    const found = await until(caption, 25000);
    return found ? {who: text(found.querySelector("strong")), line: text(found.querySelector(".caption-line")), chip: found.querySelector(".avatar").dataset.face, ring: ring(found), faces: faces()} : {error: "no caption", toasts: all("#toasts .toast").map(text)};
  };
"""
CALL = """(async () => {@HELPERS@
  document.getElementById("sub-stream-funk").click();
  const someone = await until(() => document.querySelector('#main button.linkish[title^="Open "]'), 8000);
  someone.click();
  await sleep(500);
  document.querySelector('#popup input[type=radio][value="call"]').click();
  const field = document.querySelector("#popup textarea");
  field.value = "E2E call ping";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  document.querySelector('#popup button[type="submit"]').click();
  await wholeEntry(await untilPaged(() => all("#main .entry").find((row) => row.textContent.includes("E2E call ping")), 20000));
  const entry = await until(() => all("#main .entry").find((row) => row.textContent.includes("E2E call ping") && row.querySelector('.reader[data-acked="true"] .ack')), 20000);
  const read = all("#main .entry .pill").filter((pill) => text(pill) === "Read").length;
  return {to: text(someone), receipt: entry ? entry.querySelector('.reader[data-acked="true"]').title : null, read, sent: all("#main .entry").filter((row) => row.textContent.includes("E2E call ping")).length};
})()""".replace("@HELPERS@", HELPERS)
LONG_WORDS = [f"long{index}" for index in range(900)]
LONG_CALL = """(async () => {@HELPERS@
  document.getElementById("sub-stream-funk").click();
  const someone = await until(() => document.querySelector('#main button.linkish[title^="Open "]'), 8000);
  someone.click();
  await sleep(500);
  document.querySelector('#popup input[type=radio][value="call"]').click();
  const field = document.querySelector("#popup textarea");
  field.value = "@TEXT@";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  document.querySelector('#popup button[type="submit"]').click();
  const toast = await until(() => all(".toast").find((node) => /in \\d+ parts|failed/.test(text(node))), 20000);
  return {to: text(someone), toast: toast ? text(toast) : null};
})()""".replace("@HELPERS@", HELPERS).replace("@TEXT@", " ".join(LONG_WORDS))
MEDIA_LOG = """() => {
  const keep = (entry) => {
    try {
      const list = JSON.parse(sessionStorage.getItem("e2e-media") || "[]");
      list.push({...entry, page: Math.round(performance.timeOrigin)});
      sessionStorage.setItem("e2e-media", JSON.stringify(list));
    } catch (error) {
      return;
    }
  };
  const play = HTMLMediaElement.prototype.play;
  window.e2eMedia = new Set();
  HTMLMediaElement.prototype.play = function () {
    window.e2eAudio = this;
    window.e2eMedia.add(this);
    const src = this.getAttribute("src") || "";
    const result = play.call(this);
    result.then(() => keep({play: "ok", src}), (error) => keep({play: error.name, src}));
    return result;
  };
  document.addEventListener("securitypolicyviolation", (event) => keep({csp: event.effectiveDirective, blocked: event.blockedURI}));
}"""
MEDIA = """
  const log = () => JSON.parse(sessionStorage.getItem("e2e-media") || "[]");
  const sample = () => (window.e2eAudio ? {paused: window.e2eAudio.paused, time: window.e2eAudio.currentTime, error: window.e2eAudio.error ? window.e2eAudio.error.code : null, src: window.e2eAudio.getAttribute("src")} : null);
  const advancing = async () => {
    const first = sample();
    const moved = () => {
      const now = sample();
      return Boolean(first && now && !now.paused && now.time - first.time > 0.5);
    };
    await sleep(1500);
    for (let waited = 0; waited < 12000 && !moved() && sample() && !sample().paused; waited += 250) {
      await sleep(250);
    }
    const second = sample();
    return {first, second, playing: moved()};
  };
"""
SPOT_OPEN = """
  if (location.hash !== "#radio") {
    location.hash = "#radio";
  }
  const spot = await until(() => document.querySelector("#main .radio-page"), 8000);
  await sleep(300);
"""
DEVICE_OPEN = """
  if (location.hash !== "#radio") {
    location.hash = "#radio";
  }
  const deviceMenu = await until(() => document.querySelector("#page-tools details.radio-device-menu"), 8000);
  if (deviceMenu && !deviceMenu.open) {
    deviceMenu.querySelector("summary").click();
    await sleep(300);
  }
  const spot = deviceMenu ? deviceMenu.querySelector(".radio-device-box") : null;
"""
ADD_STATION = """(async () => {@HELPERS@
  const clock = (date) => `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
@DEVICE_OPEN@
  const fold = await until(() => spot.querySelector("details.radio-station"), 8000);
  fold.open = true;
  const edit = await until(() => all("button", spot).find((button) => text(button) === "Edit stations" && button.getClientRects().length), 8000);
  edit.click();
  const form = await until(() => document.querySelector('.sheet-box form[aria-label="Stations"]'), 8000);
  all("button", form).find((button) => text(button) === "+ Station").click();
  await sleep(200);
  const row = all(".stream-row", form).pop();
  const [label, address, start, end] = all("input.field", row);
  const set = (input, value) => {
    input.value = value;
    input.dispatchEvent(new Event("input", {bubbles: true}));
  };
  set(label, "@NAME@");
  set(address, "@STATION@");
  set(start, clock(new Date(Date.now() - 3600000)));
  set(end, clock(new Date(Date.now() + 3600000)));
  all('.days input[type="checkbox"]', row).forEach((box) => {
    box.checked = true;
  });
  all("button", form).find((button) => button.type === "submit").click();
  await until(() => all("#toasts .toast").map(text).find((toast) => toast.startsWith("New station")), 8000);
  return {toasts: all("#toasts .toast").map(text)};
})()""".replace("@HELPERS@", HELPERS).replace("@DEVICE_OPEN@", DEVICE_OPEN)
STATION_NAME = "E2E tone with a very long station name that fits on no single line"
DLF_PATH = "/dlf/01/high/aac/stream.aac?aggregator=web"
DLF_NODE = "/ard/dlf/01/aac/192/stream.aac?aggregator=web"
RADIO_STATE = """(async () => {@HELPERS@@MEDIA@
  await until(() => log().some((entry) => entry.play), 8000);
  return {log: log(), media: await advancing(), toasts: all("#toasts .toast").map(text)};
})()""".replace("@HELPERS@", HELPERS).replace("@MEDIA@", MEDIA)
RADIO_VIEW = """(async () => {@HELPERS@@MEDIA@@DEVICE_OPEN@
  const fold = await until(() => spot.querySelector("details.radio-station"), 8000);
  fold.open = true;
  const row = await until(() => all('[data-station="0"]', spot).find((item) => item.getClientRects().length), 8000);
  if (!row) {
    const initial = JSON.parse(document.getElementById("state").textContent);
    return {error: "no station row", log: log(), wrapped: !String(HTMLMediaElement.prototype.play).includes("[native code]"), streams: initial.settings.streams, media: initial.media, now: new Date().toString()};
  }
  const label = row.querySelector(".station-name");
  const style = getComputedStyle(label);
  return {
    state: row.dataset.state,
    note: text(row.querySelector(".station-note")),
    title: label.title,
    line: [style.whiteSpace, style.textOverflow, label.scrollWidth > label.clientWidth, label.getBoundingClientRect().height < 2 * parseFloat(style.lineHeight)],
    media: await advancing(),
    log: log(),
    toasts: all("#toasts .toast").map(text),
  };
})()""".replace("@HELPERS@", HELPERS).replace("@MEDIA@", MEDIA).replace("@DEVICE_OPEN@", DEVICE_OPEN)
RADIO_CLICK = """(async () => {@HELPERS@@MEDIA@
  const row = document.querySelector('.radio-device-box [data-station="0"]');
  if (!row) {
    return {error: "no station row", log: log(), media: await advancing()};
  }
  const play = row.querySelector('button[data-action="play"]');
  const clicked = Boolean(sample() && sample().paused && play);
  if (clicked) {
    play.click();
  }
  await until(() => sample() && !sample().paused, 6000);
  const media = await advancing();
  const now = document.querySelector('.radio-device-box [data-station="0"]');
  return {clicked, state: now.dataset.state, note: text(now.querySelector(".station-note")), media, log: log()};
})()""".replace("@HELPERS@", HELPERS).replace("@MEDIA@", MEDIA)
RADIO_STOP = """(async () => {@HELPERS@@MEDIA@
  const row = () => document.querySelector('.radio-device-box [data-station="0"]');
  const stop = row() ? row().querySelector('button[data-action="stop"]') : null;
  if (!stop) {
    return {error: "no Stop button on the playing station", state: row() ? row().dataset.state : null, media: sample(), log: log()};
  }
  const button = [stop.getAttribute("aria-label"), stop.title, text(stop), Boolean(stop.querySelector('svg.bi use[href="#bi-stop-fill"]'))];
  stop.click();
  const paused = Boolean(await until(() => sample() && sample().paused && sample().src === null, 8000));
  const media = await advancing();
  const now = row();
  const action = now ? now.querySelector("button[data-action]") : null;
  const elements = [...new Set([...(window.e2eMedia || []), ...all("audio, video")])];
  return {
    button, paused, media, tracked: (window.e2eMedia || new Set()).size,
    state: now ? now.dataset.state : null, note: now ? text(now.querySelector(".station-note")) : null,
    action: action ? [action.dataset.action, action.getAttribute("aria-label")] : null,
    playing: elements.filter((element) => !element.paused).map((element) => element.getAttribute("src") || element.currentSrc || element.tagName),
  };
})()""".replace("@HELPERS@", HELPERS).replace("@MEDIA@", MEDIA)
SPEAK = """(async () => {@HELPERS@@SPEAKING@
  return cue("@CUE@");
})()""".replace("@HELPERS@", HELPERS).replace("@SPEAKING@", SPEAKING)
SPEAK_GRAPH = """(async () => {@HELPERS@@SPEAKING@
  location.hash = "#agents/orbit";
  const node = await until(() => document.querySelector("#main svg .node.speaking"), 6000);
  const silent = document.querySelector('#main svg .node[data-pick="s1"] .mouth');
  return {
    node: node ? node.getAttribute("aria-label") : null, ring: node ? getComputedStyle(node.querySelector("circle")).animationName : null,
    mouth: node ? getComputedStyle(node.querySelector(".mouth")).animationName : null, silent: silent ? getComputedStyle(silent).animationName : null,
  };
})()""".replace("@HELPERS@", HELPERS).replace("@SPEAKING@", SPEAKING)
SPEAK_END = """(async () => {@HELPERS@@SPEAKING@
  const ended = Boolean(await until(() => !document.querySelector("#main svg .node") || !document.querySelector("#main svg .node.speaking"), 20000));
  location.hash = "#radio";
  await until(() => document.querySelector(".radio-device-box .radio-caption"), 6000);
  const quiet = Boolean(await until(() => !caption() && !all(".avatar.speaking").length, 30000));
  await sleep(300);
  return {ended, caption: Boolean(caption()), faces: all(".avatar.speaking").length, ...(quiet ? {} : {line: caption() ? text(caption().querySelector(".caption-line")) : null, tts: performance.getEntriesByName(location.origin + "/api/tts").length})};
})()""".replace("@HELPERS@", HELPERS).replace("@SPEAKING@", SPEAKING)
PTT_KIT = """
  const form = spot ? spot.querySelector("form.composer") : null;
  const ptt = form ? form.querySelector('button[type="submit"].ptt') : null;
  const point = (kind) => ptt.dispatchEvent(new PointerEvent(kind, {bubbles: true, cancelable: true, button: 0, pointerId: 7, pointerType: "mouse"}));
  const press = async (ms, finish) => {
    point("pointerdown");
    await sleep(ms);
    await until(() => ms < 1000 || text(ptt.querySelector(".ptt-clock")) !== "0:00", 15000);
    const held = {look: ptt.dataset.ptt, red: getComputedStyle(ptt).backgroundColor, clock: text(ptt.querySelector(".ptt-clock")), meter: Boolean(ptt.querySelector("meter.ptt-level")), animation: getComputedStyle(ptt).animationName};
    finish();
    return held;
  };
  window.__ptt = window.__ptt || {voice: []};
  if (!window.__ptt.wrapped) {
    const fetched = window.fetch.bind(window);
    window.fetch = (path, init) => {
      if (String(path) === "/api/voice" && init && init.method === "POST") {
        window.__ptt.voice.push(Date.now());
      }
      return fetched(path, init);
    };
    window.__ptt.wrapped = true;
  }
  const toasts = () => all("#toasts .toast").map(text);
"""
PTT_HOLD = """(async () => {@HELPERS@@SPOT_OPEN@@PTT_KIT@
  if (!ptt) {
    return {error: "no PTT in the composer"};
  }
  const [channel, recipient] = all("select", form);
  await until(() => [...recipient.options].some((option) => option.value === "@TO@"), 8000);
  channel.value = "call";
  channel.dispatchEvent(new Event("change", {bubbles: true}));
  recipient.value = "@TO@";
  const field = form.querySelector("textarea");
  field.value = "typed and kept";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  const before = new Set(toasts());
  const idle = {look: ptt.dataset.ptt, red: getComputedStyle(ptt).backgroundColor};
  const held = await press(1500, () => {
    point("pointerup");
    ptt.click();
  });
  const sent = await until(() => toasts().find((toast) => !before.has(toast) && toast.startsWith("Call to")), 60000);
  await until(() => field.value === "", 5000);
  await sleep(300);
  return {
    channels: all("option", channel).map((option) => option.value),
    recipients: all("option", recipient).map((option) => option.value),
    idle, held, sent, after: ptt.dataset.ptt, left: field.value, voices: window.__ptt.voice.length,
    record: all("button", form).filter((button) => text(button) === "Record").length,
    clashes: (() => {@CLASHES@
      return clashes(form);
    })(),
  };
})()""".replace("@HELPERS@", HELPERS).replace("@SPOT_OPEN@", SPOT_OPEN).replace("@PTT_KIT@", PTT_KIT).replace("@CLASHES@", OVERLAP)
PTT_CLICK = """(async () => {@HELPERS@@SPOT_OPEN@@PTT_KIT@
  const field = form.querySelector("textarea");
  field.value = "clicked words";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  const [before, voices] = [new Set(toasts()), window.__ptt.voice.length];
  await press(200, () => {
    point("pointerup");
    ptt.click();
  });
  const sent = await until(() => toasts().find((toast) => !before.has(toast) && toast.startsWith("Call to")), 20000);
  await until(() => field.value === "", 5000);
  return {sent, left: field.value, voices: window.__ptt.voice.length - voices};
})()""".replace("@HELPERS@", HELPERS).replace("@SPOT_OPEN@", SPOT_OPEN).replace("@PTT_KIT@", PTT_KIT)
PTT_CANCEL = """(async () => {@HELPERS@@SPOT_OPEN@@PTT_KIT@
  const field = form.querySelector("textarea");
  field.value = "never sent";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  const [before, voices] = [new Set(toasts()), window.__ptt.voice.length];
  const slid = await press(1200, () => {
    point("pointerleave");
    point("pointerup");
  });
  await sleep(800);
  const escaped = await press(1200, () => {
    document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
    point("pointerup");
    ptt.click();
  });
  await sleep(3000);
  return {slid: slid.look, escaped: escaped.look, after: ptt.dataset.ptt, fresh: toasts().filter((toast) => !before.has(toast) && toast.includes(" to ")), voices: window.__ptt.voice.length - voices, left: field.value, status: text(form.querySelector(".composer-status"))};
})()""".replace("@HELPERS@", HELPERS).replace("@SPOT_OPEN@", SPOT_OPEN).replace("@PTT_KIT@", PTT_KIT)
CLEAR_MAYDAY = """(async () => {@HELPERS@
  const questions = [];
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path).startsWith("/api/board/")) {
      posted.push(String(path));
    }
    return send(path, init);
  };
  await until(() => document.querySelector('#main [role="toolbar"], #page-tools [role="toolbar"]'), 8000);
  const toolbar = all('#main [role="toolbar"] button, #main [role="toolbar"] summary, #page-tools [role="toolbar"] button, #page-tools [role="toolbar"] summary').map(name);@SPOT_OPEN@
  const button = await until(() => spot && all("form.composer .mayday-toggle", spot).find((node) => name(node) === "Cancel mayday" && node.getAttribute("aria-pressed") === "true"), 8000);
  if (!button) {
    return {error: "no pressed Cancel mayday toggle next to PTT", toolbar};
  }
  const [title, shownLabel, next] = [button.title, text(button), Boolean(button.previousElementSibling && button.previousElementSibling.matches(".ptt-split"))];
  const answer = async (yes) => {
    button.click();
    const box = await until(() => spot.querySelector("form.composer .mayday-confirm"), 4000);
    if (box) {
      questions.push(text(box.querySelector("p")));
      all("button", box).find((node) => text(node) === (yes ? "Cancel mayday" : "Cancel")).click();
    }
  };
  const shown = new Set(all("#toasts .toast"));
  const fresh = () => all("#toasts .toast").filter((node) => !shown.has(node)).map(text);
  await answer(false);
  await sleep(800);
  const declined = {question: questions.slice(), posted: posted.slice(), toasts: fresh()};
  await answer(true);
  const done = await until(() => fresh().find((toast) => toast.startsWith("Cancel mayday")), 15000);
  await sleep(600);
  return {toolbar, title, shown: shownLabel, next, declined, accepted: {question: questions.slice(declined.question.length), posted: posted.slice(declined.posted.length)}, done, after: [text(button), button.getAttribute("aria-pressed")]};
})()""".replace("@HELPERS@", HELPERS).replace("@SPOT_OPEN@", SPOT_OPEN)
SPOT_SEND = """(async () => {@HELPERS@
  const questions = [];
  window.confirm = (question) => {
    questions.push(question);
    return true;
  };
  await until(() => document.querySelector('#page-tools [role="toolbar"]'), 8000);
  const tab = document.getElementById("tab-radio");
  const main = document.getElementById("main");
  const closed = [Boolean(main.querySelector(".radio-page")), tab.getAttribute("aria-current")];
  tab.click();
  const spot = await until(() => main.querySelector(".radio-page"), 8000);
  await sleep(400);
  const form = spot.querySelector("form.composer");
  const [channel, recipient] = all("select", form);
  const field = form.querySelector("textarea");
  const found = {
    closed,
    open: [Boolean(spot), tab.getAttribute("aria-current"), location.hash],
    inline: [getComputedStyle(spot).position, main.contains(spot), spot.firstElementChild.getBoundingClientRect().width >= spot.getBoundingClientRect().width - 2],
    toolbar: all('#page-tools [role="toolbar"] > *').map((node) => name(node.tagName === "DETAILS" ? node.querySelector("summary") : node)),
    channels: all("option", channel).map((option) => option.value),
    record: all("button", form).filter((button) => button.hasAttribute("aria-pressed") && !button.matches(".mic, .mayday-toggle")).map(text),
    heads: all("h1, h2, .box-title", main).filter((node) => text(node) === "Radio").length,
    send: all(".ptt-split :is(button, summary)", form).filter((node) => !node.closest(".menu-box")).map((node) => [name(node), node.title]),
    mayday: [text(form.querySelector(".mayday-toggle")), form.querySelector(".mayday-toggle").getAttribute("aria-pressed"), form.querySelector(".mayday-toggle").previousElementSibling.matches(".ptt-split")],
    @FITS@,
  };
  await until(() => [...recipient.options].some((option) => option.value === "Stage"), 8000);
  found.runs = [];
  for (const cls of found.channels) {
    channel.value = cls;
    channel.dispatchEvent(new Event("change", {bubbles: true}));
    const direct = !recipient.closest("label").hidden;
    if (direct) {
      recipient.value = "Stage";
    }
    field.value = `@TEXT@ ${cls}`;
    field.dispatchEvent(new Event("input", {bubbles: true}));
    const shown = new Set(all("#toasts .toast"));
    const prompts = questions.length;
    const submit = form.querySelector('button[type="submit"]');
    submit.click();
    const toast = await until(() => all("#toasts .toast").filter((node) => !shown.has(node)).map(text).find((entry) => entry.includes(" to ")), 20000);
    await until(() => !submit.disabled, 20000);
    found.runs.push({cls, direct, toast, question: questions.slice(prompts), left: field.value});
  }
  document.getElementById("toasts").replaceChildren();
  return found;
})()""".replace("@HELPERS@", HELPERS).replace("@FITS@", FITS)
RADIO_JUMP = """(async () => {@HELPERS@
  const page = await until(() => location.hash === "#radio" && document.querySelector("#main .radio-page"), 8000);
  if (!page) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(200);
  return {
    hash: location.hash, tab: document.getElementById("tab-radio").getAttribute("aria-current"),
    cards: [...page.children].map((node) => node.getAttribute("aria-label")),
    header: all("#frame-actions button[id]").map((button) => [button.id, name(button), text(button)]), radioTab: Boolean(document.getElementById("tab-radio")),
    spot: Boolean(document.getElementById("radio-spot")),
  };
})()""".replace("@HELPERS@", HELPERS)
CANCELED = """() => {
  window.e2ePasskeys = 0;
  if (navigator.credentials) {
    navigator.credentials.get = () => {
      window.e2ePasskeys += 1;
      return Promise.reject(new DOMException("The operator canceled.", "NotAllowedError"));
    };
  }
}"""
JUMPED = {
    "hash": "#radio", "tab": "page", "cards": ["Speak", "Radio log"],
    "header": [["grant-select", "Select", "Select"], ["bubbles-toggle", "Speech bubbles", ""], ["master-open", "Master cleanup", ""], ["palette-open", "Commands", ""], ["settings-open", "Settings", ""]], "radioTab": True, "spot": False,
}
BELLS = """
  const bell = (label) => spot.querySelector(`.radio-face button[aria-label="${label} tone"]`);
  const ring = async (label, want) => {
    for (let press = 0; press < 3 && bell(label).dataset.bell !== want; press += 1) {
      bell(label).click();
      await sleep(100);
    }
  };
"""
BELL_SAVE = """(async () => {@HELPERS@@CLASHES@@DEVICE_OPEN@@BELLS@
  const face = spot.querySelector(".radio-face");
  const found = {
    tones: all(".radio-knobs .knob-label", face).map(text),
    bells: all(".radio-knobs .knob-toggle", face).map((button) => name(button)),
    clashes: [clashes(face)],
    @FITS@,
  };
  const squelch = face.querySelector('input[aria-label="Squelch"]');
  squelch.value = "@SQUELCH@";
  squelch.dispatchEvent(new Event("input", {bubbles: true}));
  await ring("All radio", "@RADIO@");
  await ring("Post and calls to you", "@POST@");
  await sleep(200);
  const kept = JSON.parse(localStorage.getItem("kvb-orchestrator.radio"));
  found.kept = [kept.squelch, kept.sounds.radio.on, kept.classes.includes("post")];
  found.after = [bell("All radio").dataset.bell, bell("Post and calls to you").dataset.bell];
  document.getElementById("settings-open").click();
  const sheet = await until(() => document.querySelector(".sheet-box form.settings"), 4000);
  found.general = {sections: all("section > h3", sheet).map(text), radio: all('[aria-label="Squelch"], [aria-label="Classes"], [aria-label="Speakers"], [aria-label="Mode"], .sound-row, .stream-row', sheet).length};
  document.querySelector(".sheet-head button").click();
  return found;
})()""".replace("@HELPERS@", HELPERS).replace("@CLASHES@", OVERLAP).replace("@DEVICE_OPEN@", DEVICE_OPEN).replace("@BELLS@", BELLS).replace("@FITS@", FITS)
BELL_READ = """(async () => {@HELPERS@@DEVICE_OPEN@@BELLS@
  const face = spot ? spot.querySelector(".radio-face") : null;
  if (!face) {
    return {error: text(document.getElementById("main"))};
  }
  return {
    squelch: Number(face.querySelector('input[aria-label="Squelch"]').value),
    radio: bell("All radio").dataset.bell,
    post: bell("Post and calls to you").dataset.bell,
    @FITS@,
  };
})()""".replace("@HELPERS@", HELPERS).replace("@DEVICE_OPEN@", DEVICE_OPEN).replace("@BELLS@", BELLS).replace("@FITS@", FITS)


class Station(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.server.moved:
            self.send_response(302)
            self.send_header("Location", self.server.moved)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = self.server.body
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        with contextlib.suppress(OSError):
            self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return
