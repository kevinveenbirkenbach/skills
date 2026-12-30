#!/usr/bin/env node
"use strict";
/**
 * Args:
 *   holds <marker>: exit 0 when the managed settings hold a hook whose command contains marker, else 1.
 *   projects <profile>: print projectSettings(profile), one per line.
 *
 * Environment:
 *   KVB_MANAGED_SETTINGS  the managed settings file, default MANAGED_DEFAULT.
 */

const fs = require("fs");
const path = require("path");

const MANAGED_DEFAULT = "/etc/claude-code/managed-settings.json";
const PYTHON = "/usr/bin/python3 -I -S";
const SITED = "/usr/bin/python3 -I";
const AS_MAIN = `'import importlib.util as u,sys;s=u.spec_from_file_location("__main__",sys.argv[1]);m=u.module_from_spec(s);sys.argv=sys.argv[1:];sys.modules["__main__"]=m;s.loader.exec_module(m)'`;
const MUST = true;
const OPTIONAL = false;
const LISTEN = { asyncRewake: true, timeout: 21600 };
const SCRIPT_HOOKS = [
  ["kvb-org-organize/scripts/watch.py", "UserPromptSubmit", null, "watch", {}, OPTIONAL],
  ["kvb-org-radio/scripts/radio.py", "UserPromptSubmit", null, "hook", {}, MUST],
  ["kvb-org-radio/scripts/radio.py", "PostToolBatch", null, "tool", {}, MUST],
  ["kvb-org-radio/scripts/radio.py", "SessionStart", "resume", "listen", LISTEN, MUST],
  ["kvb-org-radio/scripts/radio.py", "Stop", null, "listen", LISTEN, MUST],
  ["kvb-org-radio/scripts/radio.py", "Stop", null, "mailbox", {}, MUST],
  ["kvb-org-operator/scripts/operator.py", "Stop", null, "remind", {}, MUST],
  ["kvb-org-radio/scripts/radio.py", "PreToolUse", "Edit|Write|MultiEdit|NotebookEdit", "block", {}, MUST],
  ["kvb-org-organize/scripts/hooks.py", "PreToolUse", "Bash", "pre-bash", {}, MUST],
  ["kvb-org-organize/scripts/hooks.py", "PostToolUse", "Bash", "post-bash", {}, MUST],
  ["kvb-org-organize/scripts/hooks.py", "PreToolUse", "Agent|Task", "pre-agent", {}, MUST],
  ["kvb-org-organize/scripts/hooks.py", "SessionStart", null, "session-start", {}, MUST],
  ["kvb-org-perform/scripts/log.py", "PreToolUse", "Agent|Task|SendMessage", "spawn", {}, OPTIONAL],
  ["kvb-org-perform/scripts/log.py", "PostToolUse", "Agent|Task", "done", {}, OPTIONAL],
  ["kvb-org-organize/scripts/spawnguard.py", "SubagentStop", null, "stop", {}, OPTIONAL],
  ["kvb-org-organize/scripts/spawnguard.py", "SessionEnd", null, "end", {}, OPTIONAL],
  ["kvb-agent-optimize/scripts/graph.py", "PreToolUse", "Read|Edit|Write|MultiEdit|NotebookEdit|Grep|Glob", "hook", { timeout: 30 }, OPTIONAL],
  ["kvb-org-organize/scripts/account.py", "SessionStart", null, "hook", {}, OPTIONAL],
];
const HANDING = "memory-handing.on";
const SWITCHED_HOOKS = [
  ["kvb-dream/scripts/hand.py", "PreToolUse", "Read|Edit|Write|MultiEdit|NotebookEdit", "hook", { timeout: 10 }, OPTIONAL, HANDING],
  ["kvb-dream/scripts/hand.py", "SessionStart", null, "hook", { timeout: 10 }, OPTIONAL, HANDING],
];
const COUNCIL_GATE = ["kvb-org-organize/scripts/council.py", "PreToolUse", "Edit|Write|MultiEdit|NotebookEdit", "gate"];

const skillFile = (skills, script) => JSON.stringify(path.join(skills, ...script.split("/")));
const scriptCommand = (file, sub) => `[ -f ${file} ] && ${PYTHON} -c ${AS_MAIN} ${file} ${sub}`;
/**
 * @param {string} file the quoted path of a script.
 * @param {string} sub its subcommand.
 * @param {string} name a file of the durable council root the operator's signed switch makes.
 * @returns {string} the command that starts nothing and succeeds while that file or the script is missing.
 */
const switchedCommand = (file, sub, name) => `[ ! -f "\${XDG_STATE_HOME:-$HOME/.local/state}/agents-council/${name}" ] || [ ! -f ${file} ] || ${PYTHON} -c ${AS_MAIN} ${file} ${sub}`;
const councilCommand = (file, sub) => `${PYTHON} ${file} ${sub}`;
const ran = (hook, script, sub) => String(hook.command).includes(script) && String(hook.command).endsWith(` ${sub}`);
const MUST_HAVE = [...SCRIPT_HOOKS.filter((row) => row[5]), COUNCIL_GATE].map(([script, event, , sub]) => [event, script, sub]);

/**
 * @param {string} skills the installed skills directory the hook commands run from.
 * @returns {Object} the hooks object of the must-have skill hooks, as enable-plugins.js writes each of them.
 */
function mustHaveHooks(skills) {
  const hooks = {};
  const add = (event, matcher, hook) => {
    hooks[event] = hooks[event] || [];
    hooks[event].push(matcher ? { matcher, hooks: [hook] } : { hooks: [hook] });
  };
  for (const [script, event, matcher, sub, extra, must] of SCRIPT_HOOKS) {
    if (must) add(event, matcher, { type: "command", command: scriptCommand(skillFile(skills, script), sub), ...extra });
  }
  const [council, event, matcher, sub] = COUNCIL_GATE;
  add(event, matcher, { type: "command", command: councilCommand(skillFile(skills, council), sub) });
  return hooks;
}

const managedPath = () => process.env.KVB_MANAGED_SETTINGS || MANAGED_DEFAULT;

/**
 * @param {string} file a JSON file.
 * @returns {Object} its object; {} while it is missing, unreadable or holds none.
 */
function jsonObject(file) {
  try {
    const data = JSON.parse(fs.readFileSync(file, "utf8"));
    return data && typeof data === "object" && !Array.isArray(data) ? data : {};
  } catch {
    return {};
  }
}

const readManaged = () => jsonObject(managedPath());

const eventsOf = (settings) => (settings.hooks && typeof settings.hooks === "object" ? settings.hooks : {});
const commands = (entries) => (Array.isArray(entries) ? entries : []).flatMap((entry) => (Array.isArray(entry && entry.hooks) ? entry.hooks : []));

/**
 * @param {Object} managed readManaged().
 * @param {string} event the hook event, e.g. SessionStart.
 * @param {string} script the hook script, e.g. kvb-org-radio/scripts/radio.py.
 * @param {string} sub its subcommand.
 * @returns {boolean} whether the managed settings run script with sub as a hook of event.
 */
const held = (managed, event, script, sub) => commands(eventsOf(managed)[event]).some((hook) => ran(hook, script, sub));

/**
 * @param {Object} settings a parsed user settings object, changed in place.
 * @param {Object} managed readManaged().
 * @returns {number} how many hooks left settings: every must-have hook the managed settings hold, so none runs twice;
 * an entry left without hooks goes with it.
 */
function dropManaged(settings, managed) {
  const gone = MUST_HAVE.filter(([event, script, sub]) => held(managed, event, script, sub));
  let dropped = 0;
  for (const [event, entries] of Object.entries(settings.hooks || {})) {
    if (!Array.isArray(entries)) continue;
    const drop = (hook) => gone.some(([at, script, sub]) => at === event && ran(hook, script, sub));
    settings.hooks[event] = entries
      .map((entry) => {
        if (!Array.isArray(entry.hooks)) return entry;
        const kept = entry.hooks.filter((hook) => !drop(hook));
        dropped += entry.hooks.length - kept.length;
        return { ...entry, hooks: kept };
      })
      .filter((entry) => !Array.isArray(entry.hooks) || entry.hooks.length > 0);
  }
  return dropped;
}

/**
 * @param {string} profile Claude Code's ~/.claude.json, whose projects object names every project folder.
 * @returns {string[]} the .claude/settings.local.json of each of those projects that runs a must-have hook already:
 * a session reads the hooks of its project, never those of ~/.claude/settings.local.json.
 */
function projectSettings(profile) {
  const ours = (settings) => MUST_HAVE.some(([event, script, sub]) => held(settings, event, script, sub));
  return Object.entries(jsonObject(profile).projects || {})
    .map(([folder]) => path.join(folder, ".claude", "settings.local.json"))
    .filter((file) => ours(jsonObject(file)));
}

const VERBS = {
  holds: (marker) => (Object.values(eventsOf(readManaged())).flatMap(commands).some((hook) => String(hook.command).includes(marker)) ? 0 : 1),
  projects: (profile) => {
    projectSettings(profile).forEach((file) => console.log(file));
    return 0;
  },
};

module.exports = { PYTHON, SITED, AS_MAIN, SCRIPT_HOOKS, SWITCHED_HOOKS, COUNCIL_GATE, MUST_HAVE, skillFile, scriptCommand, switchedCommand, councilCommand, ran, mustHaveHooks, managedPath, readManaged, held, dropManaged };

if (require.main === module) {
  const [verb, argument] = process.argv.slice(2);
  if (!Object.hasOwn(VERBS, verb || "") || !argument) {
    console.error("usage: hook-set.js holds <marker> | projects <profile>");
    process.exit(2);
  }
  process.exit(VERBS[verb](argument));
}
