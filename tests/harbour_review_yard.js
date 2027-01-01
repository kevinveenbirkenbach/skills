const fs = require("fs");
const vm = require("vm");
const [tabPath, runsPath, modelPath, layoutPath, spritesPath, planPath, pagePath, overlayPath, brushPath, given] = process.argv.slice(1);
global.QueueTab = require(tabPath);
global.ReviewRuns = require(runsPath);
global.HarbourModel = require(modelPath);
global.HarbourLayout = harbourLayout(layoutPath);
global.HarbourReview = require(planPath);
const HARBOUR_SPRITES = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const opened = [];
const entries = [];
const page = {HARBOUR_SPRITES, ReviewRuns, HarbourReview, document: {}, state: {queue_jobs: []}, openQueueJob: (id) => opened.push(["job", id]), go: (...where) => opened.push(["go", ...where]),
  HarbourBrush: {...require(brushPath), colours: () => (tone) => tone}, HarbourRegistry: {register: (kind, entry) => entries.push({kind, ...entry})}};
vm.runInNewContext(fs.readFileSync(pagePath, "utf8"), page);
const yard = (state, harbour) => {
  const input = {state, harbour};
  const extras = ["entities", "sprites"].flatMap((kind) => entries.filter((entry) => entry.kind === kind).map((entry) => ({id: entry.id, [kind]: (model, scene) => entry[kind](model, scene, input)})));
  const model = HarbourModel.build(input);
  return {model, scene: HarbourLayout.place(model, HARBOUR_SPRITES, {}, extras)};
};
const sigOf = (harbour) => JSON.stringify(entries.find((entry) => entry.kind === "entities").sig({state: {}, harbour}));
const crates = (scene) => scene.entities.filter((one) => one.kind === HarbourReview.KIND).map((one) => ({...one,
  sprites: scene.sprites.filter((sprite) => sprite.entity === one.id && sprite.sprite).map((sprite) => sprite.sprite),
  marks: scene.sprites.filter((sprite) => sprite.entity === one.id && sprite.paint).sort((a, b) => a.x - b.x).map(({paint, lens, x, y, w, h}) => ({paint, lens: lens || null, box: {x, y, w, h}}))}));
const painted = (paint) => {
  const seen = {fills: [], texts: []};
  const ctx = {save() {}, restore() {}, beginPath() {}, arc() {}, stroke() {}, fill() {
    seen.fills.push(this.fillStyle);
  }, fillRect() {
    seen.fills.push(this.fillStyle);
  }, fillText(text) {
    seen.texts.push(text);
  }};
  entries.find((entry) => entry.kind === "paint" && entry.id === paint).draw(ctx, {x: 0, y: 0, w: 20, h: 20}, {bg: "paper", bad: "bad"});
  return {fill: seen.fills[0], text: seen.texts.join("")};
};
