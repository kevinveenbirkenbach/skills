import {spawn} from "node:child_process";
import {once} from "node:events";
import {existsSync, mkdirSync, mkdtempSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {discard} from "./e2e/driver.mjs";

const profile = mkdtempSync(join(tmpdir(), "late-profile-"));
const folder = join(profile, "Default");
mkdirSync(folder);
const browser = spawn("sleep", ["60"]);
await once(browser, "spawn");
const writer = spawn(process.execPath, [new URL("late_writer.mjs", import.meta.url).pathname, folder, process.argv[2]]);
await once(writer.stdout, "data");
await discard(browser, profile);
process.stdout.write(JSON.stringify({left: existsSync(profile), ended: browser.signalCode}));
