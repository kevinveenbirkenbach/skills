async ({rest, inboxTurn, state}) => {
  const before = state();
  inboxTurn("Previous page").click();
  await rest();
  return {before, after: state()};
};
