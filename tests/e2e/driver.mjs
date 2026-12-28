import {once} from "node:events";
import {readFileSync, rmSync} from "node:fs";

const ANSWER_MS = 240000;
const TERM_MS = 3000;
const REMOVALS = 20;
const REMOVAL_MS = 200;

// Returns {binary, plan}: the browser binary and the parsed plan.json named by the driver's two arguments.
export function readPlan() {
  const [binary, planFile] = process.argv.slice(2);
  return {binary, plan: JSON.parse(readFileSync(planFile, "utf8"))};
}

/**
 * @param browser the spawned process
 * @param banner the pattern of the line it prints to stderr, its first group the address
 * @param path appended to that address
 * @param ms how long the line may take
 * @returns an open WebSocket to the browser; it rejects when the browser cannot start, ends or stays silent
 */
export async function dial(browser, banner, path, ms) {
  const address = await new Promise((resolve, reject) => {
    let text = "";
    const timer = setTimeout(() => reject(new Error(`no debugger address: ${text.slice(-500)}`)), ms);
    browser.stderr.on("data", (chunk) => {
      text += chunk;
      const found = banner.exec(text);
      if (found) {
        clearTimeout(timer);
        resolve(found[1]);
      }
    });
    browser.on("error", reject);
    browser.on("exit", (code) => reject(new Error(`browser exited with ${code}: ${text.slice(-500)}`)));
  });
  const socket = new WebSocket(`${address}${path}`);
  await new Promise((resolve, reject) => {
    socket.onopen = resolve;
    socket.onerror = () => reject(new Error(`no debugger at ${address}`));
  });
  return socket;
}

/**
 * @param browser the spawned process, killed after TERM_MS when it ignores SIGTERM
 * @param profile its folder, which goes only after the process: a browser still writes to it while it shuts down, and
 * its helper processes for a moment longer, so each try starts at the files again
 */
export async function discard(browser, profile) {
  const ended = once(browser, "exit");
  if (browser.kill()) {
    const timer = setTimeout(() => browser.kill("SIGKILL"), TERM_MS);
    await ended;
    clearTimeout(timer);
  }
  for (let left = REMOVALS; left > 0; left -= 1) {
    try {
      rmSync(profile, {recursive: true, force: true});
      return;
    } catch (error) {
      if (left === 1) {
        throw error;
      }
      await new Promise((resolve) => setTimeout(resolve, REMOVAL_MS));
    }
  }
}

// Args: socket an open WebSocket to the browser; browser its spawned process; label names the protocol in errors;
// failure(data) returns the Error a reply carries, else null; event(data) sees every message.
// Returns call({method, ...}): sends it with a fresh id and resolves with the reply's result; it rejects on an error
// reply, after ANSWER_MS without one, or once the socket closes or the browser exits.
export function connect(socket, browser, label, failure, event) {
  const waiting = new Map();
  let next = 0;
  const failAll = (why) => {
    for (const {reject} of waiting.values()) {
      reject(new Error(why));
    }
    waiting.clear();
  };
  socket.onclose = () => failAll(`${label} socket closed`);
  browser.on("exit", (code) => failAll(`browser exited with ${code}`));
  socket.onmessage = (message) => {
    const data = JSON.parse(message.data);
    event(data);
    if (data.id && waiting.has(data.id)) {
      const {resolve, reject} = waiting.get(data.id);
      waiting.delete(data.id);
      const error = failure(data);
      if (error) {
        reject(error);
      } else {
        resolve(data.result);
      }
    }
  };
  return (payload) => {
    next += 1;
    const id = next;
    socket.send(JSON.stringify({id, ...payload}));
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        waiting.delete(id);
        reject(new Error(`${payload.method} got no answer within ${ANSWER_MS} ms`));
      }, ANSWER_MS);
      const settle = (finish) => (value) => {
        clearTimeout(timer);
        finish(value);
      };
      waiting.set(id, {resolve: settle(resolve), reject: settle(reject)});
    });
  };
}
