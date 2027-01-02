async ({fadeSwap, keepTyping}) => {
  const box = document.body.appendChild(document.createElement("div"));
  const row = (tag) => {
    const item = document.createElement("p");
    const field = document.createElement(tag);
    item.dataset.ref = "one";
    field.dataset.grow = "";
    field.setAttribute("aria-label", "Note of the probe");
    field.value = "hello world";
    item.append(field);
    return [item];
  };
  const typed = {};
  for (const tag of ["textarea", "input"]) {
    box.replaceChildren(...row(tag));
    box.querySelector(tag).focus();
    box.querySelector(tag).setSelectionRange(6, 11);
    await fadeSwap(box, row(tag), keepTyping);
    document.execCommand("insertText", false, "X");
    typed[tag] = box.querySelector(tag).value;
  }
  box.remove();
  return typed;
};
