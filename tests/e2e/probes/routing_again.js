(async (args, {until, rest, controlsTab}) => {
  if (!(await controlsTab("rules/routing"))) {
    return {error: "no routing leaf"};
  }
  const form = () => document.querySelector("#main form.routing-form");
  if (!(await until(form, 8000))) {
    return {error: "no routing form"};
  }
  await rest();
  return Object.fromEntries(args.names.map((name) => [name, form().querySelector(`[name="${name}"]`).value]));
})
