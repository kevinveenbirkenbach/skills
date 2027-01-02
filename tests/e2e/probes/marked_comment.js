async ({until, text, state}) => {
  const field = await until(() => document.querySelector("#sheet:not([hidden]) .sheet-box textarea"), 4000);
  return {title: text(document.querySelector(".sheet-head .panel-title")), lines: text(document.querySelector(".sheet-box .who code")), focused: Boolean(field) && document.activeElement === field, ...state()};
};
