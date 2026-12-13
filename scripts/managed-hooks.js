#!/usr/bin/env node
"use strict";
/**
 * Args:
 *   stage.json      Quality's latest sandbox stage of the managed settings; every key of it is kept as it is.
 *   hub-hooks.json  the hooks `orchestrator.sh hook-render` wrote: the hub client's PermissionRequest and closing hooks.
 *   skills          the installed skills directory the skill hooks run from, e.g. ~/.claude/skills.
 *   folder          where must-have-hooks.json, managed-settings.json and install-managed-settings.sh go (mode 0700).
 *
 * Outputs:
 *   managed-settings.json        the stage with the must-have hooks (hook-set.js mustHaveHooks() and the hub hooks).
 *   install-managed-settings.sh  refuses unless the stage, the hooks and the rendered file still hold the sha256 they
 *     had here and the installed file is still the one seen here, then installs the file root-owned 0644 and drops
 *     the must-have hooks from the user settings.
 *
 * Exit codes:
 *   1  an unreadable input.
 *   2  a usage error.
 */

const crypto = require("crypto");
const fs = require("fs");
const path = require("path");
const hookSet = require("./hook-set");

const HOOKS_FILE = "must-have-hooks.json";
const SETTINGS_FILE = "managed-settings.json";
const INSTALL_FILE = "install-managed-settings.sh";

const args = process.argv.slice(2);
if (args.length !== 4) {
  console.error("usage: managed-hooks.js <stage.json> <hub-hooks.json> <skills> <folder>");
  process.exit(2);
}
const [stagePath, hubPath, skills, folder] = args.map((arg) => path.resolve(arg));

/**
 * @param {string} file a JSON file.
 * @returns {Object} its object; exits 1 naming the file when it holds none.
 */
function object(file) {
  try {
    const data = JSON.parse(fs.readFileSync(file, "utf8"));
    if (data && typeof data === "object" && !Array.isArray(data)) return data;
  } catch (error) {
    console.error(`skills: ${file} holds no JSON (${error.message}); nothing rendered`);
    process.exit(1);
  }
  console.error(`skills: ${file} holds no JSON object; nothing rendered`);
  process.exit(1);
}

/**
 * @param {Object} base a hooks object, kept first per event.
 * @param {Object} added a hooks object appended per event.
 * @returns {Object} both, every event of either.
 */
function merged(base, added) {
  const out = { ...base };
  for (const [event, entries] of Object.entries(added)) out[event] = [...(Array.isArray(out[event]) ? out[event] : []), ...entries];
  return out;
}

const sha = (bytes) => crypto.createHash("sha256").update(bytes).digest("hex");
const quoted = (text) => `'${String(text).replace(/'/g, "'\\''")}'`;
const json = (data) => Buffer.from(JSON.stringify(data, null, 2) + "\n");

const stageBytes = fs.readFileSync(stagePath);
const stage = object(stagePath);
const hub = object(hubPath);
const hooks = { hooks: merged(hookSet.mustHaveHooks(skills), hub.hooks && typeof hub.hooks === "object" ? hub.hooks : {}) };
const stageHooks = stage.hooks && typeof stage.hooks === "object" && !Array.isArray(stage.hooks) ? stage.hooks : {};
const settings = { ...stage, hooks: merged(stageHooks, hooks.hooks) };
const target = hookSet.managedPath();
let installed = "";
try {
  installed = sha(fs.readFileSync(target));
} catch (error) {
  if (error.code !== "ENOENT") {
    console.error(`skills: ${target} is unreadable (${error.code}); nothing rendered`);
    process.exit(1);
  }
}
const hooksBytes = json(hooks);
const settingsBytes = json(settings);
const repo = path.resolve(__dirname, "..");
const script = `#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd -- "$(dirname -- "\${BASH_SOURCE[0]}")" && pwd)"
STAGE=${quoted(stagePath)}
TARGET=${quoted(target)}
REPO=${quoted(repo)}
STAGE_SHA=${sha(stageBytes)}
HOOKS_SHA=${sha(hooksBytes)}
EXPECTED=${sha(settingsBytes)}
OLD=${installed}
pinned() {
	if [[ "$(sha256sum -- "$1" | cut -d' ' -f1)" != "$2" ]]; then
		echo "refusing: $1 no longer has the sha256 $2 of the render; run make install again" >&2
		exit 1
	fi
}
pinned "\${STAGE}" "\${STAGE_SHA}"
pinned "\${HERE}/${HOOKS_FILE}" "\${HOOKS_SHA}"
pinned "\${HERE}/${SETTINGS_FILE}" "\${EXPECTED}"
python3 -I -m json.tool "\${HERE}/${SETTINGS_FILE}" >/dev/null
if [[ -n "\${OLD}" ]]; then
	pinned "\${TARGET}" "\${OLD}"
elif [[ -e "\${TARGET}" || -L "\${TARGET}" ]]; then
	echo "refusing: \${TARGET} appeared after the render; run make install again" >&2
	exit 1
fi
sudo install -D -o root -g root -m 0644 "\${HERE}/${SETTINGS_FILE}" "\${TARGET}"
pinned "\${TARGET}" "\${EXPECTED}"
KVB_MANAGED_SETTINGS="\${TARGET}" node "\${REPO}/scripts/enable-plugins.js" "\${HOME}/.claude/settings.local.json"
KVB_MANAGED_SETTINGS="\${TARGET}" bash "\${REPO}/scripts/orchestrator.sh" hook
echo "installed \${TARGET} (\${EXPECTED}): stage \${STAGE_SHA} plus the must-have hooks \${HOOKS_SHA}; restart every Claude session so it loads them"
`;
const scriptBytes = Buffer.from(script);

fs.mkdirSync(folder, { recursive: true, mode: 0o700 });
fs.writeFileSync(path.join(folder, HOOKS_FILE), hooksBytes, { mode: 0o600 });
fs.writeFileSync(path.join(folder, SETTINGS_FILE), settingsBytes, { mode: 0o600 });
fs.writeFileSync(path.join(folder, INSTALL_FILE), scriptBytes, { mode: 0o700 });
const install = path.join(folder, INSTALL_FILE);
console.log(`skills: rendered ${path.join(folder, SETTINGS_FILE)} (${sha(settingsBytes)}) from ${stagePath} (${sha(stageBytes)}) and the must-have hooks (${sha(hooksBytes)}); install it with the CLI row: echo ${quoted(`${sha(scriptBytes)}  ${install}`)} | sha256sum -c - && bash ${quoted(install)}`);
