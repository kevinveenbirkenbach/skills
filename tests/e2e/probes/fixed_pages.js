(async (size, {rest, rowView}) => {
  RowViews.pages = (heights) => Array.from({length: Math.ceil(heights.length / size)}, (_, at) => [[at * size, Math.min((at + 1) * size, heights.length)]]);
  await rowView("cards");
  await rowView("lines");
  await rest();
})
