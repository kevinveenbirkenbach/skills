(async () => {
  PAGE_PARTS;
  const ran = [];
  window.addEventListener("message", (event) => ran.push(event.data));
  await screenShown(8000);
  if (!(await until(card, 8000)) || (card().dataset.card !== "@COMMIT@" && !(await pick("@COMMIT@")))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const file = (path) => card().querySelector(`.match-file[data-path="${path}"]`);
  const pictures = (path) => file(path).querySelector(".image-diff");
  const folded = all(".match-file", card()).filter((node) => node.dataset.path !== "changed.png");
  const found = {sides: {}, ran, facts: {}};
  for (const path of PICTURE_PATHS) {
    file(path).open = true;
    pictures(path).scrollIntoView({block: "start"});
    await until(() => all("figure img", file(path)).filter((image) => image.complete && image.naturalWidth).length === 2, 8000);
    found.sides[path] = all("figure", file(path)).map((figure) => ({label: text(figure.querySelector("strong")), size: text(figure.querySelector("figcaption .muted")), unsigned: Boolean(figure.querySelector(".image-uncovered")),
      drawn: [figure.querySelector("img").naturalWidth, figure.querySelector("img").naturalHeight], local: figure.querySelector("img").src.startsWith("blob:"), still: all("canvas", figure).length}));
  }
  for (const path of ["broken.png", "font.woff2"]) {
    file(path).open = true;
    pictures(path).scrollIntoView({block: "start"});
    await until(() => pictures(path).dataset.state !== "waiting", 8000);
    found.facts[path] = {text: text(pictures(path)), images: all("img", file(path)).length};
  }
  found.scripts = [document.title.includes("ran"), all(".image-diff script, .image-diff svg:not(.bi), .image-diff object, .image-diff iframe", card()).length];
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  const wanted = file("changed.png");
  folded.forEach((node) => { node.open = false; });
  wanted.open = true;
  pictures("changed.png").scrollIntoView({block: "start"});
  await rest();
  return found;
})()
