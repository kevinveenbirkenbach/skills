const {readFileSync} = require("node:fs");
const inbox = require(`${process.argv[2]}/openproject.js`);
const {statuses, overrides} = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(inbox.standing(statuses, overrides)));
