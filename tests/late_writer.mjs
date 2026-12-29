import {writeFileSync} from "node:fs";
import {join} from "node:path";

const [folder, ms] = [process.argv[2], Number(process.argv[3])];
const until = Date.now() + ms;
process.stdout.write("writing\n");
for (let turn = 0; Date.now() < until; turn += 1) {
  try {
    writeFileSync(join(folder, `state${turn}`), "x");
  } catch (error) {
    if (error.code !== "ENOENT") {
      throw error;
    }
    break;
  }
}
