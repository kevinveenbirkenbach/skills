import {once} from "node:events";
import {readFileSync, rmSync} from "node:fs";
import {setTimeout as sleep} from "node:timers/promises";
import {pageWaits} from "./page_waits.mjs";

export const WAITS = `(${pageWaits})();`;
const ANSWER_MS = 240000;
const TERM_MS = 3000;
const REPLACED = 5;
const INPUTS = ["tabTo", "click", "menu", "keys", "type", "drag", "hover"];
const EMPTIED = 50;
const EMPTY_MS = 200;
const LOOK_MS = 20;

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
 * its helper processes even a moment longer, so a folder that fills again is emptied again
 */
export async function discard(browser, profile) {
  const ended = once(browser, "exit");
  if (browser.kill()) {
    const timer = setTimeout(() => browser.kill("SIGKILL"), TERM_MS);
    await ended;
    clearTimeout(timer);
  }
  for (let left = EMPTIED; ; left -= 1) {
    try {
      rmSync(profile, {recursive: true, force: true});
      return;
    } catch (error) {
      if (left <= 1) {
        throw error;
      }
    }
    await sleep(EMPTY_MS);
  }
}

// Args: socket an open WebSocket to the browser; browser its spawned process; label names the protocol in errors;
// failure(data) returns the Error a reply carries, else null; event(data) sees every message.
// Returns call({method, ...}): sends it with a fresh id and resolves with the reply's result; it rejects on an error
// reply, after ANSWER_MS without one, or once the socket closes or the browser exits, and at once from then on.
export function connect(socket, browser, label, failure, event) {
  const waiting = new Map();
  let next = 0;
  let gone = null;
  const failAll = (why) => {
    gone = gone || why;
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
  return async (payload) => {
    if (gone) {
      throw new Error(gone);
    }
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

/**
 * @param thrown the text of an error of the page
 * @returns the sentence of a need() that ended without its answer, or null when the page threw something else
 */
export const missing = (thrown) => (/^(?:Error: )?(.+ did not come within \d+ ms.*)$/m.exec(thrown) || [])[1] || null;
/**
 * @param index the place of the step in the plan, counted from 0
 * @param step the step itself
 * @returns the words a failure of that step starts with
 */
export const place = (index, step) => `step ${index + 1}${step.url ? ` (${step.url})` : ""}`;

/**
 * @param url the address the page was sent to, for the sentence of the error
 * @param born async () => the time origin of the document the page shows; it throws while there is none
 * @param before what born() gave before the load
 * @param ms how long the document may take
 * @returns once the page shows the document of the load; it throws when after ms the page still shows the one before,
 * because a probe would read that one
 */
export async function opened(url, born, before, ms) {
  const end = Date.now() + ms;
  let why = "";
  const look = async () => {
    try {
      const now = await born();
      why = "";
      return now;
    } catch (error) {
      why = `, the last look failed with: ${error.message}`;
      return null;
    }
  };
  for (let now = await look(); now === null || now === before; now = await look()) {
    if (Date.now() > end) {
      throw new Error(`${url} opened no document within ${ms} ms${why}`);
    }
    await sleep(LOOK_MS);
  }
}

/**
 * @param selector the element the focus walks to, for the sentence of the error
 * @param reached async () => whether it has the focus
 * @param tab async () => one press of Tab, drawn by the page
 * @param limit the most presses
 * @returns once the element has the focus; it throws when it never gets there: the keys after it would go to another one
 */
export async function reach(selector, reached, tab, limit) {
  for (let left = limit; !(await reached()); left -= 1) {
    if (left <= 0) {
      throw new Error(`${limit} presses of Tab never reached ${selector}`);
    }
    await tab();
  }
}

/**
 * @param selector the element to click; this runs in the page
 * @returns [x, y], the middle of the first shown element it matches, scrolled into view; it throws when there is none or
 * another element lies over that point, so a person could not click it either
 */
export function middleOf(selector) {
  const node = [...document.querySelectorAll(selector)].find((one) => one.getClientRects().length);
  if (!node) {
    throw new Error(`nothing shown matches ${selector}`);
  }
  node.scrollIntoView({block: "center", inline: "center", behavior: "instant"});
  const box = node.getBoundingClientRect();
  const middle = [box.x + box.width / 2, box.y + box.height / 2];
  const over = document.elementFromPoint(...middle);
  if (!over || !(node.contains(over) || over.contains(node))) {
    throw new Error(`${selector} lies under ${over ? `${over.tagName} ${over.className}` : "the edge of the window"}`);
  }
  return middle;
}

/**
 * @param found {results, errors, missing, late} of a plan, printed as the last words of the driver. With a sentence in
 * missing, of a need() that ended in vain, the sentences also go to stderr and the exit code is 1: no later step can be
 * trusted then
 */
export function report(found) {
  console.log(JSON.stringify(found));
  if (found.missing.length) {
    console.error([...found.late, ...found.errors, ...found.missing].join("\n"));
    process.exitCode = 1;
  }
}

/**
 * @param evaluate async (expression) => the value of expression in the page, a promise awaited; it throws an Error that
 * holds what the page threw, or says that the document went away under it
 * @returns {rest, ready, late, ended}, the waits between the steps of a plan. Each ends when the page is ready; one that ends
 * without keeps a sentence. rest() goes after an input, ready(step) before the input and the probe of a step: its condition,
 * its pause or, after a load and before an input, a page at rest. late(where) hands out all sentences since the last call,
 * ended(where, error) those of a step that error ended early: what the page still had open and, last, what did not come
 */
export function stepWaits(evaluate) {
  const again = async (expression) => {
    for (let left = REPLACED; ; left -= 1) {
      try {
        return await evaluate(expression);
      } catch (error) {
        if (left <= 1 || missing(error.message) || !/context|navigated|discarded|no such frame/i.test(error.message)) {
          throw error;
        }
      }
    }
  };
  const rest = () => again("window.e2eWaits ? window.e2eWaits.rest() : true");
  const until = ([what, expression]) => again(`window.e2eWaits.need(${JSON.stringify(what)}, () => (${expression})).then(() => true)`);
  const ready = async (step) => {
    if (step.until) {
      await until(step.until);
    } else if (step.wait !== undefined) {
      await sleep(step.wait);
      return;
    }
    if ((step.url && !step.until) || INPUTS.some((input) => step[input] !== undefined)) {
      await rest();
    }
  };
  const late = async (where) => (await again("window.e2eWaits ? window.e2eWaits.late.splice(0) : []")).map((sentence) => `${where}: ${sentence}`);
  const ended = async (where, error) => [...(await late(where).catch(() => [])), `${where}: ${missing(error.message) || error.message}`];
  return {rest, ready, late, ended};
}
