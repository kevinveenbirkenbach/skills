/**
 * @returns {object} per colour of the picture on the page, as "red,green,blue", the pixels it fills
 */
() => {
  const picture = document.querySelector("img");
  const canvas = document.createElement("canvas");
  canvas.width = picture.naturalWidth;
  canvas.height = picture.naturalHeight;
  const context = canvas.getContext("2d");
  context.drawImage(picture, 0, 0);
  const {data} = context.getImageData(0, 0, canvas.width, canvas.height);
  const found = {};
  for (let at = 0; at < data.length; at += 4) {
    const colour = data.slice(at, at + 3).join(",");
    found[colour] = colour in found ? found[colour] + 1 : 1;
  }
  return found;
}
