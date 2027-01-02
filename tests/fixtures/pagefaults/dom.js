const fs = require("fs");
const path = require("path");
const vm = require("vm");

const FOCUSABLE = new Set(["A", "BUTTON", "INPUT", "SELECT", "SUMMARY", "TEXTAREA"]);
const TOKEN = /([a-z][\w-]*)|\.([\w-]+)|#([\w-]+)|\[([\w-]+)(?:="((?:[^"\\]|\\.)*)")?\]/gi;

class Node {
  constructor() {
    Object.assign(this, {parentNode: null, childNodes: []});
  }

  get isConnected() {
    return this.parentNode ? this.parentNode.isConnected : Boolean(this.root);
  }

  get parentElement() {
    return this.parentNode;
  }

  contains(node) {
    return Boolean(node) && (node === this || this.contains(node.parentNode));
  }

  remove() {
    if (this.parentNode) {
      const doc = this.parentNode.ownerDocument;
      this.parentNode.childNodes = this.parentNode.childNodes.filter((node) => node !== this);
      this.parentNode = null;
      if (doc && this.contains(doc.activeElement)) {
        doc.activeElement = doc.body;
      }
    }
  }
}

class Text extends Node {
  constructor(data) {
    super();
    this.data = String(data);
  }

  get textContent() {
    return this.data;
  }
}

class Element extends Node {
  constructor(tag, ownerDocument) {
    super();
    const props = new Map();
    Object.assign(this, {
      tagName: tag.toUpperCase(), ownerDocument, attrs: new Map(), listeners: new Map(), typed: null, scrollTop: 0, scrollHeight: 0, clientHeight: 0, clientWidth: 0, clientLeft: 0, box: {left: 0, top: 0, width: 10, height: 10}, scrolled: [],
      style: {setProperty: (key, value) => props.set(key, String(value)), getPropertyValue: (key) => props.get(key) || ""},
      classList: {
        add: (...names) => this.setAttribute("class", [...new Set([...this.classes(), ...names])].join(" ")),
        remove: (...names) => this.setAttribute("class", this.classes().filter((name) => !names.includes(name)).join(" ")),
        contains: (name) => this.classes().includes(name),
        toggle: (name, on) => this.classList[(on === undefined ? !this.classes().includes(name) : on) ? "add" : "remove"](name),
      },
      dataset: new Proxy({}, {
        get: (target, key) => (this.hasAttribute(`data-${this.kebab(key)}`) ? this.getAttribute(`data-${this.kebab(key)}`) : undefined),
        set: (target, key, value) => {
          this.setAttribute(`data-${this.kebab(key)}`, value);
          return true;
        },
        deleteProperty: (target, key) => {
          this.attrs.delete(`data-${this.kebab(key)}`);
          return true;
        },
        has: (target, key) => this.hasAttribute(`data-${this.kebab(key)}`),
      }),
    });
  }

  kebab(key) {
    return String(key).replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);
  }

  classes() {
    return (this.getAttribute("class") || "").split(/\s+/).filter(Boolean);
  }

  setAttribute(key, value) {
    this.attrs.set(key, String(value));
  }

  getAttribute(key) {
    return this.attrs.has(key) ? this.attrs.get(key) : null;
  }

  hasAttribute(key) {
    return this.attrs.has(key);
  }

  toggleAttribute(name, on) {
    this[on ? "setAttribute" : "removeAttribute"](name, "");
  }

  removeAttribute(key) {
    this.attrs.delete(key);
  }

  get className() {
    return this.getAttribute("class") || "";
  }

  get id() {
    return this.getAttribute("id") || "";
  }

  get title() {
    return this.getAttribute("title") || "";
  }

  get hidden() {
    return this.hasAttribute("hidden");
  }

  set hidden(on) {
    this[on ? "setAttribute" : "removeAttribute"]("hidden", "");
  }

  get open() {
    return this.hasAttribute("open");
  }

  set open(on) {
    this[on ? "setAttribute" : "removeAttribute"]("open", "");
  }

  get disabled() {
    return this.hasAttribute("disabled");
  }

  set disabled(on) {
    this[on ? "setAttribute" : "removeAttribute"]("disabled", "");
  }

  get value() {
    return this.typed === null ? (this.tagName === "TEXTAREA" ? this.textContent : this.getAttribute("value") || "") : this.typed;
  }

  set value(text) {
    this.typed = String(text);
  }

  get children() {
    return this.childNodes.filter((node) => node instanceof Element);
  }

  get textContent() {
    return this.childNodes.map((node) => node.textContent).join("");
  }

  set textContent(text) {
    this.replaceChildren(text);
  }

  get outerHTML() {
    const name = this.tagName.toLowerCase();
    return `<${name}${[...this.attrs].map(([key, value]) => ` ${key}="${value}"`).join("")}>${this.childNodes.map((node) => (node instanceof Element ? node.outerHTML : node.textContent)).join("")}</${name}>`;
  }

  put(at, nodes) {
    for (const node of nodes.map((one) => (one instanceof Node ? one : new Text(one)))) {
      node.remove();
      node.parentNode = this;
      this.childNodes.splice(at < 0 ? this.childNodes.length : at, 0, node);
      at += at < 0 ? 0 : 1;
    }
  }

  append(...nodes) {
    this.put(-1, nodes);
  }

  prepend(...nodes) {
    this.put(0, nodes);
  }

  before(...nodes) {
    this.parentNode.put(this.parentNode.childNodes.indexOf(this), nodes);
  }

  insertBefore(node, next) {
    node.remove();
    this.put(next ? this.childNodes.indexOf(next) : -1, [node]);
    return node;
  }

  after(...nodes) {
    this.parentNode.put(this.parentNode.childNodes.indexOf(this) + 1, nodes);
  }

  replaceChildren(...nodes) {
    [...this.childNodes].forEach((node) => node.remove());
    this.append(...nodes);
  }

  replaceWith(node) {
    this.before(node);
    this.remove();
  }

  every() {
    return this.children.flatMap((node) => [node, ...node.every()]);
  }

  simple(part) {
    const found = [...part.matchAll(TOKEN)];
    return found.map(([text]) => text).join("") === part && found.every(([, tag, name, id, key, value]) => (tag ? this.tagName === tag.toUpperCase() : name ? this.classes().includes(name) : id ? this.id === id
      : value === undefined ? this.hasAttribute(key) : this.getAttribute(key) === value.replace(/\\(.)/g, "$1")));
  }

  reached(parts) {
    const rest = [...parts];
    if (!this.simple(rest.pop())) {
      return false;
    }
    const child = rest[rest.length - 1] === ">";
    const above = child ? rest.slice(0, -1) : rest;
    let node = above.length ? this.parentNode : null;
    while (node && !node.reached(above)) {
      node = child ? null : node.parentNode;
    }
    return !above.length || Boolean(node);
  }

  matches(selector) {
    return selector.split(",").some((one) => this.reached(one.trim().split(/\s+/)));
  }

  querySelectorAll(selector) {
    if (selector.startsWith(":scope > ")) {
      return this.children.filter((node) => node.matches(selector.slice(9)));
    }
    return this.every().filter((node) => node.matches(selector));
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  closest(selector) {
    return this.matches(selector) ? this : this.parentNode ? this.parentNode.closest(selector) : null;
  }

  shut() {
    const fold = this.parentNode ? this.parentNode.closest("details") : null;
    return this.hidden || (fold && !fold.open && this.tagName !== "SUMMARY") || Boolean(this.parentNode && this.parentNode.shut());
  }

  focus(how) {
    if (this.isConnected && !this.disabled && !this.shut() && (FOCUSABLE.has(this.tagName) || this.hasAttribute("tabindex"))) {
      const last = this.ownerDocument.activeElement;
      this.ownerDocument.activeElement = this;
      if (!(how && how.preventScroll)) {
        this.scrolled.push("focus");
      }
      if (last !== this) {
        last.fire("focusout", {relatedTarget: this});
        this.fire("focusin", {relatedTarget: last});
      }
    }
  }

  blur() {
    this.ownerDocument.activeElement = this.ownerDocument.body;
    this.fire("focusout", {relatedTarget: null});
  }

  select() {
    this.setSelectionRange(0, this.value.length);
  }

  setSelectionRange(from, to) {
    Object.assign(this, {selectionStart: from, selectionEnd: to});
  }

  addEventListener(name, run, capture) {
    const early = capture === true || Boolean(capture && capture.capture);
    this.listeners.set(name, [...(this.listeners.get(name) || []).filter((one) => one.run !== run || one.early !== early), {run, early}]);
  }

  removeEventListener(name, run, capture) {
    const early = capture === true || Boolean(capture && capture.capture);
    this.listeners.set(name, (this.listeners.get(name) || []).filter((one) => one.run !== run || one.early !== early));
  }

  dispatchEvent(event) {
    return this.fire(event.type, event);
  }

  fire(type, more = {}) {
    const line = [];
    for (let node = this; node; node = node.parentNode) {
      line.push(node);
    }
    let stopped = false;
    const event = {type, bubbles: true, defaultPrevented: false, ...more, target: this, stopPropagation: () => {
      stopped = true;
    }, preventDefault: () => {
      event.defaultPrevented = true;
    }};
    const call = (node, early) => {
      if (!stopped) {
        (node.listeners.get(type) || []).filter((one) => one.early === early).forEach((one) => one.run({...event, currentTarget: node, preventDefault: event.preventDefault, stopPropagation: event.stopPropagation}));
      }
    };
    [...line].reverse().forEach((node) => call(node, true));
    (event.bubbles ? line : [this]).forEach((node) => call(node, false));
    return event;
  }

  click() {
    this.fire("click");
  }

  getBoundingClientRect() {
    const {left, top, width, height} = this.box;
    return {left, top, width, height, right: left + width, bottom: top + height};
  }

  getClientRects() {
    return this.isConnected && !this.shut() ? [this.getBoundingClientRect()] : [];
  }

  scrollIntoView(how) {
    this.scrolled.push(how);
  }
}

/**
 * @returns {Element} a document whose body is connected and holds the focus.
 */
function page() {
  const doc = new Element("#document", null);
  Object.assign(doc, {root: true, ownerDocument: doc, documentElement: new Element("html", doc), body: new Element("body", doc), hidden: false,
    createElement: (tag) => new Element(tag, doc), createElementNS: (space, tag) => new Element(tag, doc), createTextNode: (text) => new Text(text), getElementById: (id) => doc.every().find((node) => node.id === id) || null});
  doc.activeElement = doc.body;
  doc.append(doc.documentElement);
  doc.documentElement.append(doc.body);
  return doc;
}

/**
 * @returns {Object} the timers of a window, which run only when run(ms) moves their clock on, and now().
 */
function clock() {
  let at = 0;
  let last = 0;
  const due = new Map();
  return {
    now: () => at,
    setTimeout: (run, ms) => {
      last += 1;
      due.set(last, {run, at: at + ms});
      return last;
    },
    clearTimeout: (id) => due.delete(id),
    setInterval: (run, ms) => {
      last += 1;
      const id = last;
      const beat = () => {
        due.set(id, {at: at + ms, run: beat});
        run();
      };
      due.set(id, {at: at + ms, run: beat});
      return id;
    },
    clearInterval: (id) => due.delete(id),
    waiting: () => due.size,
    run: (ms) => {
      const end = at + ms;
      for (;;) {
        const [next] = [...due].filter(([, one]) => one.at <= end).sort((a, b) => a[1].at - b[1].at || a[0] - b[0]);
        if (!next) {
          break;
        }
        due.delete(next[0]);
        at = next[1].at;
        next[1].run();
      }
      at = end;
    },
  };
}

const stub = new Proxy(function () {}, {
  get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : key === "then" ? undefined : stub),
  has: () => true,
  apply: () => stub,
  construct: () => stub,
});

/**
 * @param {string[]} names template files, in their order on the page.
 * @param {Object} given the globals the test provides; every other unknown name is a silent stand-in.
 * @param {string[]} wanted the names to hand out.
 * @returns {Object} the wanted names, and scope, the globals: a name set there replaces the page's use of a global.
 */
function load(names, given, wanted) {
  const folder = path.resolve(__dirname, "../../../orchestrator/templates");
  const source = names.map((name) => fs.readFileSync(path.join(folder, name), "utf8")).join("\n");
  const scope = new Proxy(given, {
    has: (target, key) => typeof key === "string" && (key in target || !(key in globalThis)),
    get: (target, key) => (key === Symbol.unscopables ? undefined : key in target ? target[key] : stub),
  });
  return {...vm.compileFunction(`with (scope) {\n${source}\nreturn {${wanted.join(", ")}};\n}`, ["scope"])(scope), scope: given};
}

const settle = async () => {
  for (let round = 0; round < 12; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};

/**
 * @param name - a page script that exports what it offers.
 */
const real = (name) => require(path.join(__dirname, "../../../orchestrator/templates", name));

module.exports = {Element, Node, Text, clock, load, page, real, settle, stub};
