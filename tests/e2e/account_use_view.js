() => {
  const within = (root) => (root === undefined ? document : root);
  const all = (selector, root) => [...within(root).querySelectorAll(selector)];
  const one = (selector, root) => within(root).querySelector(selector);
  const text = (node) => (node ? node.textContent.replace(/\s+/g, " ").trim() : null);
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const cell = (id) => one(`#main .res-accounts tr[data-account="${id}"] [data-cell="usage"]`);
  const field = (id) => one("input", cell(id));
  const question = () => (one("#sheet").hidden ? null : text(one("#sheet [data-use-question]")));

  async function until(holds) {
    const end = Date.now() + 15000;
    while (!holds() && Date.now() < end) {
      await pause(50);
    }
    return Boolean(holds());
  }

  const settled = async () => {
    await until(() => all('#main .res-accounts [data-cell="usage"]').length > 0);
    await pause(400);
  };

  const read = (id) => {
    const bar = one('[role="meter"]', cell(id));
    return {value: text(one("[data-usage-value]", cell(id))), kind: one("[data-use-kind]", cell(id)).dataset.useKind, line: text(one(".acc-kind", cell(id))), ahead: text(one("[data-ahead]", cell(id))),
      models: all(".acc-model", cell(id)).map(text), tint: cell(id).closest("tr").dataset.tint || null, why: one(".acc-state", cell(id).closest("tr")).getAttribute("title"), now: bar.getAttribute("aria-valuenow"), said: bar.getAttribute("aria-valuetext"), pace: bar.dataset.pace};
  };

  const advice = () => Object.fromEntries(["take", "next", "reader"].map((key) => [key, text(one(`#main .acc-advice [data-advice-${key}]`))]));

  const room = () => {
    const box = one("#main .res-accounts").getBoundingClientRect();
    return {sideways: document.documentElement.scrollWidth > innerWidth + 1, cut: all("#main .acc-advice li, #main .acc-use, #main .acc-model").filter((node) => node.scrollWidth > node.clientWidth + 1).length,
      outside: all("#main .acc-advice li").filter((node) => node.getBoundingClientRect().right > box.right + 1).length};
  };

  const drag = (id) => {
    const bar = one('[role="meter"]', cell(id));
    const rect = bar.getBoundingClientRect();
    const send = (type, part) => bar.dispatchEvent(new PointerEvent(type, {bubbles: true, cancelable: true, pointerId: 1, isPrimary: true, clientX: rect.left + rect.width * part, clientY: rect.top + rect.height / 2}));
    send("pointerdown", 0.1);
    send("pointermove", 0.9);
    send("pointerup", 0.9);
    bar.click();
  };

  const press = (node, key) => node.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));

  const open = async (id, byKey) => {
    if (byKey) {
      cell(id).focus();
      press(cell(id), "Enter");
    } else {
      cell(id).dispatchEvent(new MouseEvent("dblclick", {bubbles: true, cancelable: true}));
    }
    await until(() => field(id) !== null);
  };

  const type = async (id, value, byKey = false) => {
    await open(id, byKey);
    field(id).value = value;
    press(field(id), "Enter");
    await until(() => question() !== null || cell(id).hasAttribute("data-error"));
  };

  const answer = async (id, stores) => {
    const button = stores ? one("#sheet [data-use-store]") : all("#sheet .actions button").find((node) => text(node) === "Cancel");
    button.click();
    await until(() => question() === null);
    await pause(600);
    return read(id);
  };

  const becomes = async (id, value) => {
    const now = Date.now;
    Date.now = () => now() + 120000;
    const seen = await until(() => read(id).value.startsWith(value));
    Date.now = now;
    return seen;
  };

  window.accountUseView = {advice, all, answer, becomes, cell, drag, field, one, open, pause, press, question, read, room, settled, text, type, until};
}
