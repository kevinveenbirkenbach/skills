import {spawn} from "node:child_process";
import {existsSync, readdirSync} from "node:fs";
import {discard} from "../driver.mjs";

const [binary, profile] = process.argv.slice(2);
const browser = spawn(binary, [profile], {stdio: "ignore"});
while (!existsSync(`${profile}/Default`) || !readdirSync(`${profile}/Default`).length) {
  await new Promise((resolve) => setTimeout(resolve, 10));
}
await discard(browser, profile);
process.stdout.write(JSON.stringify({ended: browser.signalCode, gone: !existsSync(profile)}));
