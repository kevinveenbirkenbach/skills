"use strict";

const fs = require("fs");

const short = (commit) => (commit ? `commit ${commit.slice(0, 12)}` : "an unknown commit");

/**
 * @param {object} pins the pinned commit by the name of its marketplace
 * @param {string} file installed_plugins.json of Claude Code
 * @returns {string[]} a line for each installed plugin that runs another commit than its pin
 */
function offPin(pins, file) {
  if (!fs.existsSync(file)) return [];
  let installs;
  try {
    installs = Object.entries(JSON.parse(fs.readFileSync(file, "utf8")).plugins).flatMap(([plugin, list]) => list.map((one) => ({ ...one, plugin })));
  } catch (err) {
    return [`skills: ${file} cannot be read (${err.message}); compare the commits by hand with "claude plugin list".`];
  }
  const lines = new Set();
  for (const { plugin, version, gitCommitSha } of installs) {
    const market = plugin.slice(plugin.lastIndexOf("@") + 1);
    const pin = pins[market];
    if (pin && gitCommitSha !== pin) {
      lines.add(`skills: ${plugin} ${version} runs ${short(gitCommitSha)}, the pin is ${short(pin)}; the install does not update it. Read what its hooks do, then run "claude plugin marketplace update ${market}" and "claude plugin update ${plugin}".`);
    }
  }
  return [...lines];
}

module.exports = { offPin };
