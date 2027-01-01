(async (args, {all, name, painted, queuePage, screenShown, text, until}) => {
  await screenShown(8000);
  await queuePage();
  (await until(() => document.getElementById("queue-sub-settings"), 8000)).click();
  const dots = () => all('#main [data-pager="queue-controls"] .leaf-pager-dot');
  if (!(await until(() => dots().length, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const panel = () => document.getElementById("queue-sub-panel");
  const scrolls = (nodes) => nodes.filter((node) => ["auto", "scroll"].includes(getComputedStyle(node).overflowY) && node.scrollHeight > node.clientHeight + 1)
    .map((node) => `${node.tagName.toLowerCase()}.${node.className}`);
  const scrolling = () => scrolls([panel(), ...all("*", panel())]);
  const around = () => scrolls([document.scrollingElement, ...all("#main, #main *").filter((node) => node !== panel() && node.contains(panel()))]);
  const rings = () => all(".queue-profile .profile-ring circle", panel()).filter((ring) => {
    ring.scrollIntoView({block: "nearest"});
    const box = ring.getBoundingClientRect();
    const met = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return box.width > 0 && met && ring.closest(".queue-profile").contains(met);
  }).map((ring) => {
    const look = getComputedStyle(ring);
    return {profile: ring.closest(".queue-profile").dataset.profile, colour: look.stroke, width: look.strokeWidth, dashes: look.strokeDasharray};
  });
  const pages = [];
  for (let at = 0; at < dots().length; at += 1) {
    dots()[at].click();
    await until(() => dots()[at].getAttribute("aria-current") || dots()[at].getAttribute("aria-selected") === "true", 4000);
    await painted(2);
    pages.push({dot: name(dots()[at]), groups: all(".queue-group[data-group]", panel()).filter((group) => !group.closest(".queue-advanced")).map((group) => group.dataset.group), scrolling: scrolling(), around: around(), rings: rings()});
  }
  const planted = document.createElement("div");
  planted.className = "planted";
  Object.assign(planted.style, {overflowY: "auto", height: "20px"});
  planted.append(Object.assign(document.createElement("p"), {textContent: args.long}));
  panel().append(planted);
  const control = scrolling();
  planted.remove();
  return {pages, control};
})
