({all, rowOf}) => ({
  words: String(window.getSelection()),
  hidden: rowOf("echo marked words").hidden,
  rows: all("#main .inbox-list > li .command code").map((code) => code.textContent),
  float: Boolean(document.querySelector(".feedback-float:not([hidden])")),
});
