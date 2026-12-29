async (args, {sleep, text, until}) => {
  const field = await untilPaged(() => document.querySelector("#main form.hub-rules .page-days"), 8000);
  if (!field) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const before = field.value;
  field.value = String(args.days);
  field.dispatchEvent(new Event("change", {bubbles: true}));
  const section = field.closest(".page-days-section");
  section.scrollIntoView();
  await sleep(200);
  const [box, form] = [section.getBoundingClientRect(), field.closest("form")];
  form.querySelector('button[type="submit"]').click();
  const saved = await until(() => text(document.body).includes("Hub rules saved"), 8000);
  return {before, words: text(section), saved: Boolean(saved), inside: box.left >= 0 && box.right <= innerWidth + 1, wide: form.scrollWidth > form.clientWidth + 1};
};
