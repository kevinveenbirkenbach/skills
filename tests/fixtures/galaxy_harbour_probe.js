const {pathToFileURL} = require("node:url");
const [dir, three, answers] = process.argv.slice(2);

async function main() {
  const THREE = await import(pathToFileURL(three).href);
  for (const [name, file] of [["HarbourGalaxySurface", "world/surface"], ["HarbourGalaxyPaper", "draw/paper"], ["HarbourGalaxyTown", "draw/town"]]) {
    global[name] = require(`${dir}/${file}.js`);
  }
  const colours = {"--ok": "#00ff00", "--bad": "#ff0000", "--warn": "#ffaa00"};
  const planet = {id: "github.com/alpha/one", kind: "planet", ring: null, sites: 1};
  let before = null;
  const seen = JSON.parse(answers).map((answer) => {
    const town = global.HarbourGalaxySurface.town(answer, planet, before);
    before = answer;
    const models = [];
    const drawn = global.HarbourGalaxyTown.create(THREE, (name) => colours[name] || "", {load: (name) => models.push(name) && Promise.resolve(null), release: (name) => models.splice(models.indexOf(name), 1)});
    drawn.draw(town);
    const held = new Set();
    drawn.group.traverse((node) => {
      if (node.geometry) {
        held.add(node.geometry);
        node.geometry.addEventListener("dispose", () => held.delete(node.geometry));
      }
    });
    const beams = [];
    const ships = [];
    drawn.group.traverse((node) => {
      if (node.name === "signal-beam") {
        beams.push(node.material.color.getHexString());
      }
      if (node.name === "launch-pennant") {
        ships.push(node.name);
      }
    });
    const standing = [held.size, models.length];
    const spots = drawn.spots().filter((spot) => spot.kind === "launch").map((spot) => spot.name);
    drawn.dispose();
    return {standing, left: [held.size, models.length], beams, ships: ships.length, spots, open: town.sites.map((site) => site.stage), plate: town.launches.every((ship) => global.HarbourGalaxySurface.onPlate(...ship.pos))};
  });
  process.stdout.write(JSON.stringify(seen));
}

main().catch((error) => {
  process.stderr.write(String(error.stack || error));
  process.exit(1);
});
