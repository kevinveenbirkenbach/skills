async ({all}, {place}) => {
  const out = () => document.querySelector("#main .console-out");
  await need("a console longer than its box", () => out() && out().scrollHeight > out().clientHeight + place);
  await rest();
  const atEnd = out().scrollHeight - out().scrollTop - out().clientHeight < 12;
  const send = window.fetch;
  let read = 0;
  window.fetch = async (...call) => {
    const answer = await send(...call);
    if (String(call[0]).startsWith("/api/state") && !read) {
      const parse = answer.json.bind(answer);
      answer.json = async () => {
        const data = await parse();
        read += 1;
        out().scrollTop = place;
        return data;
      };
    }
    return answer;
  };
  await need("the next state of the hub", () => read);
  await e2eWaits.painted(4);
  await rest();
  return {atEnd, place: out().scrollTop, consoles: all("#main .console-out").length};
}
