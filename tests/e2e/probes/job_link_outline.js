async ({all}, {job, trigger}) => {
  const row = () => document.querySelector(`#main .data-row[data-key="${CSS.escape(job)}"]`);
  const outlined = () => Boolean(row()) && row().classList.contains("data-landed");
  (await need("the audit store of the Data tab", () => all("#main .data-store").find((node) => node.dataset.store === "audit"))).click();
  (await need("the link to the job", () => document.querySelector('#main .data-row a.data-link[data-target="job"]'))).click();
  await need("the outline of the job's row", outlined);
  await dwell(2600, "a passing mark goes after 2400 ms, and this one has to stay");
  const past = outlined();
  const jobs = all("#main .data-row").length;
  const before = row();
  await fetch(`/api/data?db=audit&table=audit&q=${trigger}`, {cache: "no-store"});
  await needWithin(15000, "the redraw of the table with one more job", () => row() && row() !== before);
  return {past, redrawn: outlined(), grew: all("#main .data-row").length - jobs, outlines: all("#main .data-landed").length};
}
