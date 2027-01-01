const AccountUse = require(process.argv[2]);

const DAY = 86400000;
const NOW = new Date(2026, 11, 23, 12, 0).getTime();
const LAST = NOW - 2 * DAY;
const moment = (at) => `day ${Math.round((at - NOW) / DAY)}`;
const use = (kind, share, extra) => ({kind, share, at: NOW / 1000, resets: null, forecast: null, models: [], ...extra});
const row = (name, state, days, told) => ({name, state, next: NOW + days * DAY, use: told});
const told = (rows) => {
  const advice = AccountUse.take(rows);
  const next = AccountUse.refill(rows);
  return {take: advice && [advice.row && advice.row.name, advice.why, AccountUse.takeText(advice, moment)], next: next && next.name};
};

console.log(JSON.stringify({
  moment: AccountUse.momentOf(new Date(2026, 11, 24, 18, 29, 59).getTime() / 1000),
  current: [
    AccountUse.current(use("read", 40), LAST),
    AccountUse.current(use("read", 40, {at: LAST / 1000 - 1, resets: 1}), LAST),
    AccountUse.current(use("hand", 40, {at: LAST / 1000 - 1}), LAST),
  ].map((found) => [found.kind, found.share]),
  forecasts: [
    use("read", 40), use("read", 40, {forecast: {full: null, share: 70, rate: 0}}), use("read", 40, {forecast: {full: (NOW + DAY) / 1000, share: 100, rate: 1}}),
    use("read", 100, {forecast: {full: NOW / 1000, share: 100, rate: 1}}),
  ].map((found) => AccountUse.forecastText(found, moment)),
  first: told([row("later", "active", 5, use("read", 10)), row("sooner", "active", 2, use("read", 59)), row("full", "exhausted", 1, use("read", 100)), row("ended", "inactive", 0, use("read", 0))]),
  reset: told([row("back", "active", 1, use("reset", null)), row("other", "active", 3, use("read", 10))]),
  unread: told([row("new", "active", 1, use("none", null)), row("known", "active", 6, use("hand", 10))]),
  guess: told([row("new", "active", 4, use("none", null)), row("full", "exhausted", 1, use("read", 99))]),
  none: told([row("late", "exhausted", 6, use("read", 100)), row("full", "exhausted", 1, use("read", 99))]),
  unknown: told([row("back", "active", 1, use("reset", null)), row("other", "active", 3, use("reset", null)), row("ended", "inactive", 1, use("read", 3))]),
  partly: told([row("back", "active", 4, use("reset", null)), row("full", "exhausted", 1, use("read", 100))]),
  nobody: told([row("ended", "inactive", 1, use("none", null))]),
  troubles: [
    {account: "", checked: null, error: ""}, {account: "a", checked: 1, error: ""}, {account: "", checked: 1, error: ""},
    ...Object.keys(AccountUse.ERRORS).map((error) => ({account: "a", checked: 1, error})),
  ].map(AccountUse.troubleText),
}));
