import {spawn} from "node:child_process";
import {existsSync, mkdirSync, writeFileSync} from "node:fs";

const [driver, profile, helper] = process.argv.slice(2);
const {discard} = await import(driver);
mkdirSync(`${profile}/Default`, {recursive: true});
for (let at = 0; at < 4000; at += 1) {
  writeFileSync(`${profile}/Default/${at}`, "x");
}
spawn(helper, [profile], {stdio: "ignore"});
const browser = spawn("sleep", ["60"], {stdio: "ignore"});
await new Promise((resolve) => setTimeout(resolve, 100));
await discard(browser, profile);
console.log(existsSync(profile));
