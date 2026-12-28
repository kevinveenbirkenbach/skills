const path = require("path");
const sloppy = (module) => Object.entries(module).filter(([, value]) => typeof value === "function" && Object.hasOwn(value, "caller")).map(([name]) => name);

console.log(JSON.stringify(Object.fromEntries(process.argv.slice(2).map((file) => [path.basename(file), sloppy(require(file))]))));
