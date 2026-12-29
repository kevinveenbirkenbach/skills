async (args, {all, sleep, text, until}) => {
  const pressed = async (index) => {
    window.__pad.buttons[index] = {pressed: true, value: 1};
    await sleep(200);
    window.__pad.buttons[index] = {pressed: false, value: 0};
    await sleep(300);
  };
  const map = await until(() => document.querySelector(".pad-map"), 10000);
  if (map) {
    map.querySelector(".pad-map-close").click();
    await until(() => !document.querySelector(".pad-map"), 3000);
  }
  if (!(await until(() => all(".match-card.front .picture-frame[data-state=shown]").length === args.count, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const thumbs = () => all(".match-card.front .picture-thumb");
  const large = () => all("#sheet:not([hidden]) .picture-large img").map((node) => node.alt);
  thumbs()[0].focus();
  await pressed(args.down);
  const reached = document.activeElement.className;
  thumbs()[0].focus();
  await pressed(args.a);
  await until(() => large().length === 1, 3000);
  const first = large();
  document.querySelector("#sheet .picture-after").focus();
  await pressed(args.a);
  const second = large();
  document.querySelector("#sheet .picture-pair").focus();
  await pressed(args.a);
  const pair = large();
  return {reached, first, second, pair, decided: all(".match-card.front .option:not(.other)[aria-pressed=true]").map(text)};
};
