async ({scope: selector, ref, opens, peeks}, {all, inboxShown, text, until}) => {
  const scope = () => document.querySelector(selector);
  if (peeks) {
    const tab = await until(() => scope() || document.querySelector(`#main .match-deck-dot[data-card="${ref}"]`), 10000);
    if (tab && !scope()) {
      tab.click();
    }
  }
  if (opens) {
    const row = await until(() => document.querySelector(`#main .inbox-list > li[data-ref="${ref}"] .headline`), 10000);
    if (row) {
      row.click();
    }
  }
  const file = (path) => scope() && scope().querySelector(`[data-path="${path}"]`);
  const marks = (path) => all(".diff-head .fold-mark, summary .fold-mark", file(path) || document.createElement("div")).map((node) => ({tag: node.tagName.toLowerCase(), mark: node.dataset.mark, shows: text(node), tip: node.title}));
  const receipt = () => file("app.py") && file("app.py").querySelector('.fold-mark[data-mark="signed"]');
  if (!(await until(receipt, 10000))) {
    return {error: text(scope() || document.getElementById("main")).slice(0, 400)};
  }
  const found = {binary: marks("font.woff2"), signed: marks("app.py")};
  await inboxShown(scope, 8000);
  const picture = file("logo.png");
  (picture.matches("details") ? picture : picture.querySelector("details")).open = true;
  picture.querySelector(".image-diff").scrollIntoView({block: "center"});
  const reason = await until(() => file("logo.png").querySelector(".image-reason"), 8000);
  found.picture = reason ? text(reason) : "";
  found.reasons = all(".image-reason", scope()).length;
  receipt().click();
  const rows = await until(() => all("#sheet .fold-audit li.audit-row").length ? all("#sheet .fold-audit li.audit-row") : null, 8000);
  found.rows = (rows || []).map((node) => ({action: node.dataset.action, text: text(node)}));
  found.sheet = text(document.querySelector("#sheet .panel-title"));
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
};
