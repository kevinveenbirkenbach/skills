#!/usr/bin/env node
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");

const settingsPath = process.argv[2];
if (!settingsPath) {
  console.error("usage: enable-plugins.js <settings.json>");
  process.exit(2);
}

const MARKETPLACES = {
  caveman: "JuliusBrussee/caveman",
  ponytail: "DietrichGebert/ponytail",
};
const PLUGINS = {
  "caveman@caveman": true,
  "ponytail@ponytail": true,
};
// Trip-wire: `codebase-memory-mcp install` registers the same server for every agent, Claude Code included; the plugin on top runs it twice.
const RETIRED_PLUGINS = { "codebase-memory@codebase-memory": "codebase-memory" };
const REMINDERS = ["kvb-dream", "kvb-coach"];
const RETIRED = [
  "autotune/hooks/reminder.sh",
  "kvb-skills-tune/hooks/reminder.sh",
  "kvb-skill-tune/hooks/reminder.sh",
];
const RENAMED = {
  "dream/hooks/reminder.sh": "kvb-dream/hooks/reminder.sh",
  "kvb-skills-dream/hooks/reminder.sh": "kvb-dream/hooks/reminder.sh",
  "kvb-skill-dream/hooks/reminder.sh": "kvb-dream/hooks/reminder.sh",
  "democracy/scripts/council.py": "kvb-org-organize/scripts/council.py",
  "democracy/scripts/watch.py": "kvb-org-organize/scripts/watch.py",
  "subagent-model/scripts/log.py": "kvb-org-perform/scripts/log.py",
  "kvb-org-organize/scripts/news.py": "kvb-org-radio/scripts/radio.py",
};

let data = {};
if (fs.existsSync(settingsPath)) {
  const raw = fs.readFileSync(settingsPath, "utf8").trim();
  if (raw) {
    try {
      data = JSON.parse(raw);
    } catch (err) {
      console.error(`skills: ${settingsPath} is not valid JSON; leaving it untouched (${err.message}).`);
      process.exit(0);
    }
  }
}

data.extraKnownMarketplaces = data.extraKnownMarketplaces || {};
const lock = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "skills-lock.json"), "utf8"));
const pins = {};
for (const [name, repo] of Object.entries(MARKETPLACES)) {
  const known = data.extraKnownMarketplaces[name];
  const locked = Object.values(lock.skills).find((entry) => entry.source === repo);
  if (!locked) throw new Error(`skills-lock.json names no commit of ${repo}`);
  if (!known || (known.source || {}).repo === repo) {
    data.extraKnownMarketplaces[name] = { ...known, source: { source: "github", repo, ref: locked.commit } };
    pins[name] = locked.commit;
  }
}
data.enabledPlugins = Object.assign(data.enabledPlugins || {}, PLUGINS);
for (const [plugin, marketplace] of Object.entries(RETIRED_PLUGINS)) {
  // Trip-wire: this file can be settings.local.json; a deleted key there lets a true in settings.json win, a false overrides it.
  data.enabledPlugins[plugin] = false;
  delete data.extraKnownMarketplaces[marketplace];
}
data.env = data.env || {};
const local = path.basename(settingsPath) === "settings.local.json";
const setElsewhere = [path.join(os.homedir(), ".claude", "settings.json"), ...(local ? [path.join(path.dirname(settingsPath), "settings.json")] : [])]
  .find((file) => fs.existsSync(file) && fs.readFileSync(file, "utf8").includes('"CLAUDE_CODE_AUTO_COMPACT_WINDOW"'));
const written = local && setElsewhere ? ["280000", "500000"] : ["280000"];
if (written.includes(data.env.CLAUDE_CODE_AUTO_COMPACT_WINDOW)) {
  if (setElsewhere) console.log(`skills: took CLAUDE_CODE_AUTO_COMPACT_WINDOW ${data.env.CLAUDE_CODE_AUTO_COMPACT_WINDOW} out of ${settingsPath}; ${setElsewhere} sets the size now.`);
  delete data.env.CLAUDE_CODE_AUTO_COMPACT_WINDOW;
}
if (!data.env.CLAUDE_CODE_AUTO_COMPACT_WINDOW && !setElsewhere) data.env.CLAUDE_CODE_AUTO_COMPACT_WINDOW = "500000";
const hookSet = require("./hook-set");
const { PYTHON, SITED, AS_MAIN, SCRIPT_HOOKS, SWITCHED_HOOKS, COUNCIL_GATE, skillFile, scriptCommand, switchedCommand, councilCommand, ran } = hookSet;
const managed = hookSet.readManaged();
const ABSOLUTE = { python3: PYTHON, bash: "/usr/bin/bash" };
require("./council-deny").withCouncilDeny(data);

const pluginRepos = new Set(Object.values(MARKETPLACES));
for (const [name, entry] of Object.entries(lock.skills)) {
  if (pluginRepos.has(entry.source)) {
    fs.rmSync(path.join(path.dirname(settingsPath), "skills", name), { recursive: true, force: true });
  }
}

data.hooks = data.hooks || {};
const retired = (hook) =>
  typeof hook.command === "string" && RETIRED.some((r) => hook.command.includes(`/skills/${r}`));
for (const [event, entries] of Object.entries(data.hooks)) {
  if (!Array.isArray(entries)) continue;
  data.hooks[event] = entries
    .map((entry) =>
      Array.isArray(entry.hooks) ? { ...entry, hooks: entry.hooks.filter((h) => !retired(h)) } : entry)
    .filter((entry) => !Array.isArray(entry.hooks) || entry.hooks.length > 0);
}
for (const entries of Object.values(data.hooks)) {
  if (!Array.isArray(entries)) continue;
  for (const entry of entries) {
    for (const hook of entry.hooks || []) {
      if (typeof hook.command !== "string") continue;
      for (const [from, to] of Object.entries(RENAMED)) {
        hook.command = hook.command.replace(`/skills/${from}`, `/skills/${to}`);
      }
      if (hook.command.includes("/skills/kvb-")) {
        hook.command = hook.command.replace(/(^|&& )(python3|bash) /, (_, lead, binary) => `${lead}${ABSOLUTE[binary]} `);
      }
    }
  }
}
// Exception: a project may run the hooks of the home without a copy of the skills; a hook on a missing file blocks every edit there.
const beside = path.join(path.dirname(settingsPath), "skills");
const skills = local && !fs.existsSync(path.join(beside, COUNCIL_GATE[0])) ? path.join(os.homedir(), ".claude", "skills") : beside;
data.hooks.UserPromptSubmit = data.hooks.UserPromptSubmit || [];
const alreadyRegistered = JSON.stringify(data.hooks.UserPromptSubmit);
for (const skill of REMINDERS) {
  if (alreadyRegistered.includes(`${skill}/hooks/reminder.sh`)) continue;
  const reminder = path.join(skills, skill, "hooks", "reminder.sh");
  data.hooks.UserPromptSubmit.push({
    hooks: [{ type: "command", command: `${ABSOLUTE.bash} ${JSON.stringify(reminder)}` }],
  });
}

data.hooks.PreToolUse = data.hooks.PreToolUse || [];
const [councilScript, councilEvent, councilMatcher, councilSub] = COUNCIL_GATE;
if (!hookSet.held(managed, councilEvent, councilScript, councilSub) && !JSON.stringify(data.hooks[councilEvent]).includes(councilScript)) {
  data.hooks[councilEvent].push({
    matcher: councilMatcher,
    hooks: [{ type: "command", command: councilCommand(skillFile(skills, councilScript), councilSub) }],
  });
}

const DISPATCHED = [
  ["kvb-org-organize/scripts/watch.py", "PostToolUse", "watch"],
  ["kvb-org-organize/scripts/watch.py", "PreToolUse", "block"],
  ["kvb-org-queue/scripts/queue.py", "PreToolUse", "block"],
  ["kvb-org-perform/scripts/log.py", "PostToolUse", "persist"],
];
for (const [script, event, sub] of DISPATCHED) {
  data.hooks[event] = (data.hooks[event] || [])
    .map((entry) => (Array.isArray(entry.hooks) ? { ...entry, hooks: entry.hooks.filter((hook) => !ran(hook, script, sub)) } : entry))
    .filter((entry) => !Array.isArray(entry.hooks) || entry.hooks.length > 0);
}
const managedDropped = hookSet.dropManaged(data, managed);
for (const [script, event, matcher, sub, extra, , name] of [...SCRIPT_HOOKS, ...SWITCHED_HOOKS]) {
  if (hookSet.held(managed, event, script, sub)) continue;
  data.hooks[event] = data.hooks[event] || [];
  const file = skillFile(skills, script);
  const command = name ? switchedCommand(file, sub, name) : scriptCommand(file, sub);
  const legacy = [SITED, PYTHON].flatMap((python) => [`${python} ${file} ${sub}`, `[ -f ${file} ] && ${python} ${file} ${sub}`])
    .concat(`[ -f ${file} ] && ${SITED} -c ${AS_MAIN} ${file} ${sub}`);
  const owner = data.hooks[event].find((entry) => (entry.hooks || []).some((hook) => ran(hook, script, sub)));
  if (owner) {
    const registered = owner.hooks.find((hook) => ran(hook, script, sub));
    if (legacy.includes(registered.command)) registered.command = command;
    if (owner.hooks.length === 1 && matcher) owner.matcher = matcher;
    continue;
  }
  const entry = { hooks: [{ type: "command", command, ...extra }] };
  data.hooks[event].push(matcher ? { matcher, ...entry } : entry);
}

fs.writeFileSync(settingsPath, JSON.stringify(data, null, 2) + "\n");
const claudeHome = path.join(os.homedir(), ".claude");
if (path.dirname(path.resolve(settingsPath)) === claudeHome) {
  for (const line of require("../tools/plugin-pins").offPin(pins, path.join(claudeHome, "plugins", "installed_plugins.json"))) console.warn(line);
}
console.log(`skills: enabled the caveman and ponytail plugins (plugin skill copies dropped from this .claude), the ${REMINDERS.join(" + ")} reminders, the kvb-org-organize claim gate, resource watch and session account hook, the kvb-org-radio hooks, the kvb-org-perform log, the kvb-agent-optimize code graph hook, the kvb-dream notes hooks that wait for their switch, one Bash hook dispatcher (radio, watch, queue, graph, log) per event and the queue's load band gate on Agent spawns in ${settingsPath}; the must-have hooks ${hookSet.managedPath()} holds stay out of it (${managedDropped} dropped here)`);
