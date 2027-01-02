const [dir, names, feed] = process.argv.slice(2);
const load = (path) => require(`${dir}/${path}.js`);
global.HarbourGalaxyOrrery = load("galaxy/world/orrery");
const World = load("galaxy/world/world");
const Levers = load("galaxy/world/levers");
const PierName = load("steer/piername");

const world = World.build(JSON.parse(feed));
const sun = world.suns[0];
const shown = World.spots(world, {level: "z1", sun: sun.id}).map((body) => [body.kind, body.name]);
const offered = Object.fromEntries([...world.bodies.values()].map((body) => [body.id, Levers.entries(body, null).map(({key, start, task, repo}) => ({key, start, task, repo}))]));
const site = Levers.entries(world.planets.find((planet) => !planet.building), {task: "req-1"}).map(({key, task, repo}) => ({key, task, repo}));
process.stdout.write(JSON.stringify({
  shown, offered, site, skipped: world.skipped, plots: world.plots.map((plot) => plot.id),
  names: JSON.parse(names).map((name) => PierName.problem(name, ["github.com/alpha/one"]) === ""),
}));
