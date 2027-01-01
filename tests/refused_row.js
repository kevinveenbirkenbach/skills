const ReleaseStates = require(process.argv[2]);
const found = ReleaseStates.rowState("signed", true, {job: {status: "refused", code: null}});
console.log(JSON.stringify([found.name, found.label, found.pill, found.symbol, ReleaseStates.cardShows(0, [found.name], 0, 1)]));
