async ({all, until}) => {
  const widget = () => document.querySelector('#main .home-tile[data-pin="panel:agents/order"] .home-order');
  const rows = () => (widget() ? all("ol.order-list > li[draggable]", widget()) : []);
  const drag = (name, data) => new DragEvent(name, {bubbles: true, cancelable: true, dataTransfer: data});
  const look = (item) => [item.hasAttribute("data-moved"), getComputedStyle(item).borderTopStyle];
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "agents/order", w: 6, h: 4}]);
  location.hash = "home";
  if (!(await until(() => rows().length > 1, 15000))) {
    return {error: "no widget rows"};
  }
  const saved = rows().map(look);
  const data = new DataTransfer();
  rows()[0].dispatchEvent(drag("dragstart", data));
  rows()[1].dispatchEvent(drag("dragover", data));
  rows()[1].dispatchEvent(drag("drop", data));
  await until(() => widget().querySelector('[data-focus="order:save"]'), 4000);
  return {saved, unsaved: rows().map(look)};
}
