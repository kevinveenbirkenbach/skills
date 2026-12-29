from __future__ import annotations

import hashlib

from hub_e2e_kit import HELPERS, LABELS
from match_deck_kit import ASK_OPENED
from stubs import STUBS

SCROLLED, READ = (hashlib.sha256(word).hexdigest() for word in (b"scrolled up", b"read to the end"))

DOCK_BAR = """
  const dockBarRows = () => {
    const bar = document.querySelector('#page-tools [role="toolbar"][aria-label="Tasks"]');
    const boxes = bar ? [...bar.children].filter((node) => node.getClientRects().length).map((node) => node.getBoundingClientRect()).sort((a, b) => a.top - b.top) : [];
    return boxes.reduce(([rows, bottom], box) => (box.top >= bottom - 1 ? [rows + 1, box.bottom] : [rows, Math.max(bottom, box.bottom)]), [0, -Infinity])[0];
  };
"""
RUN_START = """(async () => {@HELPERS@@LABELS@
  const row = (await until(() => rowOf("Row"), 8000)) && (await untilPaged(() => (rowOf("Row") && rowOf("Row").getClientRects().length ? rowOf("Row") : null), 8000));
  if (!row) {
    return {error: text(document.getElementById("main"))};
  }
  press(row, "Run");
  const toast = await until(() => all('#toasts .notice[data-tone="wait"]').find((box) => box.textContent.includes("Run")), 8000);
  const queued = await until(() => out() && line(), 15000);
  await until(() => out().textContent.includes("Row 60"), 20000);
  return {toast: text(toast), queued, running: line(), overflows: out().scrollHeight > out().clientHeight, followed: atEnd()};
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS)
RUN_HELD = """(async () => {@HELPERS@@LABELS@@ASK@
  out().scrollTop = 0;
  await rest();
  await askOpened("@SCROLLED@");
  await until(() => out().textContent.includes("Row 80"), 20000);
  await rest();
  return {held: out().scrollTop, running: line()};
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS).replace("@ASK@", ASK_OPENED).replace("@SCROLLED@", SCROLLED)
RUN_DONE = """(async () => {@HELPERS@@LABELS@@ASK@
  out().scrollTop = out().scrollHeight;
  await askOpened("@READ@");
  await until(() => document.querySelector("#main .console").dataset.status === "done", 20000);
  await rest();
  const lines = out().textContent.trim().split("\\n");
  return {done: line(), last: lines[lines.length - 1], lines: lines.length, followed: atEnd(), actions: all(":is(.item-actions, .code-foot) button", out().closest("li")).map(name)};
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS).replace("@ASK@", ASK_OPENED).replace("@READ@", READ)
INBOX_PICK = """(async () => {@HELPERS@
  navigator.credentials.get = @SIGNS@ ? navigator.credentials.get.bind(navigator.credentials) : () => Promise.reject(new DOMException("The operator canceled.", "NotAllowedError"));
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (["/api/sign", "/api/inbox/approve"].includes(String(path))) {
      posted.push([String(path), JSON.parse(init.body).items.map((item) => [item.id, item.verb, item.channel || null, item.reason])]);
    }
    return send(path, init);
  };
  const list = await until(() => document.querySelector("#main .inbox-list"), 8000);
  if (!list) {
    return {error: text(document.getElementById("main"))};
  }
  const pageAt = () => {
    const at = document.querySelector('#main .leaf-pager[data-pager="tasks/operator"] .leaf-pager-at');
    return at ? Number(text(at).split("/")[0]) - 1 : 0;
  };
  const last = all("#main .inbox-list > li").filter((li) => li.textContent.includes("echo row")).pop();
  const title = text(last.querySelector(".command code"));
  const ref = last.dataset.ref;
  await cursorTo(ref);
  await rest();
  const before = pageAt();
  await pressKey("x");
  await rest();
  const after = pageAt();
  const focused = Boolean(document.querySelector(`#main .inbox-list > li.cursor[data-ref="${ref}"]`));
  await selectRow(all("#main .inbox-list > li").find((li) => li.textContent.includes("pick a name")).dataset.ref);
  await rest();
  const buttons = all("#grant-bar .grant-split button").map(name);
  document.querySelector("#grant-bar details.grant-menu > summary").click();
  await until(() => document.querySelector("#grant-bar details.grant-menu[open]"), 2000);
  all("#grant-bar .grant-split button").find((button) => name(button).startsWith("Deny selection")).click();
  await until(() => document.querySelector(".sheet-box .actions"), 4000);
  const listed = all(".sheet-box ul.mini > li strong").map(text);
  const reason = document.querySelector(".sheet-box .deny-reason textarea");
  const reasoned = Boolean(reason && document.activeElement === reason);
  reason.value = "rebase first";
  const confirm = all(".sheet-box .actions button").find((button) => text(button).startsWith("Deny "));
  const label = text(confirm);
  const shown = new Set(all("#toasts .toast"));
  confirm.click();
  const toast = await until(() => all("#toasts .toast").filter((node) => !shown.has(node)).map(text).find((entry) => entry.startsWith("Deny selection")), 15000);
  await need("a hub that holds no row any more", async () => (await (await send("/api/state", {cache: "no-store"})).json()).inbox.every((item) => !item.held));
  return {title, before, moved: Math.abs(after - before), focused, buttons, listed, label, reasoned, toast, posted, wide: document.documentElement.scrollWidth > window.innerWidth + 1};
})()""".replace("@HELPERS@", HELPERS)
LAYOUT = """(async () => {@HELPERS@@LABELS@
  await until(() => document.querySelector("#main .console") && rowOf("Rule request"), 8000);
  const rule = rowOf("Rule request");
  return {
    kinds: all("#main .inbox-list > li").map((li) => all(".msg-meta .pill", li).map(text).find((label) => label !== "done")),
    done: all("#main .inbox-list > li[data-done]").length,
    splits: all("#main .deny-split").map((group) => all("button", group).map(name)),
    console: line(),
    followed: atEnd(),
    fits: out().getBoundingClientRect().right <= window.innerWidth,
    dry: text(rule.querySelector(".dry-run-count")),
    fields: all(".rule-request dt", rule).map(text),
    accept: all("button", rule).filter((button) => name(button) === "Accept").length,
    unlabelled: unlabelled(document),
    wide: wide(),
  };
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS)
DENY_SHEET = """(async () => {@HELPERS@@LABELS@
  const row = await until(() => rowOf("git push"), 8000);
  press(row, "Deny via …");
  const box = await until(() => document.querySelector(".sheet-box"), 4000);
  const channels = all(".deny-channels input[type=radio]", box).map((input) => [input.value, input.checked]);
  const hints = all(".deny-channel small", box).map(text);
  const recipient = box.querySelector(".deny-recipient select");
  const deny = all("button", box).find((button) => text(button) === "Deny");
  const picked = recipient.value;
  const sendable = !deny.disabled;
  recipient.value = "";
  recipient.dispatchEvent(new Event("change"));
  const blocked = deny.disabled;
  box.querySelector(".deny-channels input[value=broadcast]").click();
  const toAll = !deny.disabled;
  box.querySelector(".deny-channels input[value=call]").click();
  recipient.value = picked;
  recipient.dispatchEvent(new Event("change"));
  return {
    title: text(box.querySelector(".panel-title")),
    channels,
    hints,
    recipient: picked,
    gate: [sendable, blocked, toAll, !deny.disabled],
    reason: Boolean(box.querySelector("textarea")),
    unlabelled: unlabelled(box),
    wide: wide(),
  };
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS)
DENY = """(async () => {@HELPERS@@LABELS@
  const row = await until(() => askOf("make deploy"), 8000);
  if (!row) {
    return {error: text(document.getElementById("main"))};
  }
  press(row, "Deny via …");
  const box = await until(() => document.querySelector(".sheet-box"), 4000);
  box.querySelector('input[value="call"]').click();
  box.querySelector("textarea").value = "make the gate green first";
  press(box.querySelector(".actions"), "Deny");
  const undo = await until(() => all('#toasts .notice[data-tone="wait"]').find((toast) => toast.textContent.includes("Denial")), 8000);
  return {undo: text(undo), sheet: !document.getElementById("sheet").hidden};
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS)
DENIED = """(async () => {@HELPERS@@LABELS@
  return {gone: Boolean(await until(() => !askOf("make deploy"), 20000))};
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS)
ACCEPT = """(async () => {@HELPERS@@LABELS@
  press(rowOf("Rule request"), "Accept");
  const toast = await until(() => all("#toasts .toast").find((box) => box.textContent.includes("Created: Rule")), 15000);
  await until(() => !rowOf("Rule request"), 8000);
  return {toast: text(toast), left: Boolean(rowOf("Rule request"))};
})()""".replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS)
WATCH = """
  const questions = [];
  window.confirm = (question) => {
    questions.push(question);
    return true;
  };
  let asked = 0;
  const get = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    asked += 1;
    return @SIGNS@ ? get(options) : Promise.reject(new DOMException("The operator canceled.", "NotAllowedError"));
  };
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (["/api/choices/sign", "/api/choices", "/api/sign", "/api/inbox/approve"].includes(String(path))) {
      const body = JSON.parse(init.body);
      posted.push([String(path), Object.keys(body).sort(), body.class || null, body.to || null]);
    }
    return send(path, init);
  };
  const bar = () => document.getElementById("choice-request");
  const fresh = async (shown, prefix) => until(() => all("#toasts .toast").filter((box) => !shown.has(box)).map(text).find((entry) => entry.startsWith(prefix)), 20000);
  const fits = () => ({tall: document.documentElement.scrollHeight > window.innerHeight, wide: document.documentElement.scrollWidth > window.innerWidth + 1});
"""
CHOICE_VIEW = """(async () => {@HELPERS@@LABELS@
  const found = await until(() => document.getElementById("choice-request") && all("#main .inbox-list > li.k-decision .options").length === @CARDS@ && document.querySelector('#choice-request input[type="checkbox"]'), 8000);
  if (!found) {
    return {error: text(document.getElementById("main"))};
  }
  const box = document.getElementById("choice-request");
  const panel = await openTaskMenu("task-filter", "status");
  await rest();
  const chip = document.querySelector('#task-filter [aria-label="Task filters"] [data-filter="waits"]');
  const filter = [text(chip).replace(/[0-9]+$/, ""), String(chip.querySelector("input").checked)];
  panel.open = false;
  const closed = all("button[data-channel]", box).filter((button) => button.checkVisibility()).length;
  return {
    kinds: [...new Set(all("#main .inbox-list > li").map((li) => text(li.querySelector(".pill"))))].sort(),
    filter,
    channels: all("button[data-channel]", box).map((button) => [button.dataset.channel, name(button), button.disabled]),
    fields: all("textarea, input:not([type=checkbox])", box).length,
    agents: all('input[type="checkbox"]', box).map((input) => input.value),
    multi: [name(box.querySelector("summary")), box.open, closed, text(box.querySelector(".menu-box h3 .count")), all('input[type="checkbox"]', box).filter((input) => input.checked).length],
    bar: [box.closest('[role="toolbar"]').getAttribute("aria-label"), dockBarRows(), taskLayout()],
    cards: all("#main .inbox-list > li").filter((li) => li.querySelector(".options")).map((li) => [text(li.querySelector(".pill")), all(".option strong", li).map(text)]),
    choices: all("#main [data-column], #main .group-title, #main h2, #main h3").filter((node) => node.dataset.column === "choices" || text(node) === "Choices").length,
    unlabelled: unlabelled(document),
    tall: document.documentElement.scrollHeight > window.innerHeight,
    wide: wide(),
  };
})()""".replace("@HELPERS@", HELPERS + DOCK_BAR).replace("@LABELS@", LABELS)
CHOICE_SEND = """(async () => {@HELPERS@@WATCH@
  await openTaskMenu("task-actions");
  await rest();
  const menu = bar();
  menu.querySelector("summary").click();
  await rest();
  const boxes = all('input[type="checkbox"]', menu).slice(0, 2);
  boxes.forEach((box) => box.click());
  const counted = text(menu.querySelector(".menu-box h3 .count"));
  const opened = [menu.open, all("button[data-channel]", menu).filter((button) => button.checkVisibility()).length];
  const picked = boxes.map((box) => box.value).sort((a, b) => a.localeCompare(b));
  const runs = [];
  for (const button of all("button[data-channel]", bar())) {
    const [before, prompts, sent] = [asked, questions.length, posted.length];
    const shown = new Set(all("#toasts .toast"));
    const disabled = button.disabled;
    button.click();
    const toast = await fresh(shown, "Choice request");
    runs.push({channel: button.dataset.channel, disabled, asked: asked - before, question: questions.slice(prompts), posted: posted.slice(sent), toast});
  }
  return {picked, counted, opened, runs, fields: all("textarea, input:not([type=checkbox])", bar()).length, ...fits()};
})()""".replace("@HELPERS@", HELPERS).replace("@WATCH@", WATCH)
CHOICE_ANSWER = """(async () => {@HELPERS@@WATCH@
  const closed = [bar().open, all("button[data-channel]", bar()).filter((button) => button.checkVisibility()).length];
  const card = await until(() => all("#main .inbox-list > li").find((li) => li.textContent.includes("@QUESTION@")), 8000);
  if (!card) {
    return {error: text(document.getElementById("main"))};
  }
  const option = all("button.option", card).find((button) => text(button.querySelector("strong")) === "Wait");
  const title = option.title;
  const shown = new Set(all("#toasts .toast"));
  option.click();
  const toast = await fresh(shown, "Choice: Wait");
  const gone = @SIGNS@ ? Boolean(await until(() => !all("#main .inbox-list > li").some((li) => li.textContent.includes("@QUESTION@")), 20000)) : null;
  return {title, asked, posted, toast, gone, closed, ...fits()};
})()""".replace("@HELPERS@", HELPERS).replace("@WATCH@", WATCH)
TASKS_FIT = """(async () => {@HELPERS@
  await until(() => document.getElementById("choice-request") && document.querySelector("#main .tasks-body > *"), 8000);
  document.getElementById("toasts").replaceChildren();
  await rest();
  return {
    hash: location.hash,
    bar: all("#choice-request button[data-channel]").map((button) => button.dataset.channel),
    rows: dockBarRows(),
    layout: taskLayout(),
    columns: all("#main .task-column").map((column) => column.dataset.column),
    choices: all("#main [data-column], #main .group-title, #main h2, #main h3").filter((node) => node.dataset.column === "choices" || text(node) === "Choices").length,
    tall: document.documentElement.scrollHeight > window.innerHeight,
    wide: document.documentElement.scrollWidth > window.innerWidth + 1,
  };
})()""".replace("@HELPERS@", HELPERS + DOCK_BAR)
CHOICE_REQUEST = "send me your open decisions as choices"
GATE = "hub/runner/gate.sh"
SLOW = f"echo '{hashlib.sha256((STUBS / GATE).read_bytes()).hexdigest()}  gate' | sha256sum --check --status || exit 1; seq -f 'Row %g' 1 60; sh gate up; seq -f 'Row %g' 61 80; sh gate end; echo finished"
