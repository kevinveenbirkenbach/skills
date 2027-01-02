async ({until, rest, rowOf, state}) => {
  const before = state();
  const node = rowOf("echo marked words");
  window.__release();
  await until(() => !rowOf("echo gone"), 15000);
  await rest();
  await until(() => state().float, 4000);
  return {before, drawn: !node.isConnected, after: state()};
};
