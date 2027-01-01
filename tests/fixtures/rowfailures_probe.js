const fs = require("fs");
const vm = require("vm");

const [folder, given] = process.argv.slice(2);
const {rows, open} = JSON.parse(given);
const h = (tag, attrs, ...children) => ({tag, attrs: attrs || {}, children: children.flat(Infinity)});
const text = (node) => (typeof node === "object" ? node.children.map(text).join("") : String(node));
const all = (tag, node) => (typeof node === "object" ? [...(node.tag === tag ? [node] : []), ...node.children.flatMap((child) => all(tag, child))] : []);
const page = vm.createContext({h, revealed: (name) => `<${name}>`});
const source = ["rowfailures.js", "page-rowfailures.js"].map((name) => fs.readFileSync(`${folder}/${name}`, "utf8")).join("\n");
vm.runInContext(`${source}\nglobalThis.failedRows = failedRows;`, page);
const drawn = page.failedRows(rows);
if (drawn) {
  drawn.attrs.on.toggle({currentTarget: {open}});
}
console.log(JSON.stringify(drawn && {
  shut: drawn.attrs.open, kept: page.failedRows(rows).attrs.open, summary: text(all("summary", drawn)[0]),
  lines: all("tr", drawn).map((row) => row.children.map(text)),
}));
