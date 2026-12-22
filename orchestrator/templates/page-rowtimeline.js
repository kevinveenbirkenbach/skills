  const ROW_MARK = 22;
  const ROW_LANE_NAME = 176;
  const ROW_LANE_NAME_SLIM = 76;
  const ROW_LANE_SLIM_UNDER = 900;
  const ROW_TICKS = 5;
  const ROW_TICKS_SLIM = 3;
  const ROW_MARKED = "Entries of the mark";

  /**
   * @param {number} ts a time in seconds.
   * @param {number} span the seconds the timeline spans.
   * @returns {string} the time of day for a span of up to two days, else the day and the month.
   */
  const rowTick = (ts, span) => (span <= 2 * 86400 ? stampOf(ts).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}) : stampOf(ts).toLocaleDateString([], {day: "numeric", month: "short"}));

  /**
   * @param {Object} box a box of rows.
   * @param {Object} group {who, rows} of RowViews.groups().
   * @param {number[]} range [from, to] in seconds.
   * @param {number} width the pixels the lane's track has.
   * @returns {Element} the lane of that agent or actor: who it is and one mark per entry over the range; marks that
   * would overlap are one mark with their number (RowViews.marks()), and a mark opens its entries. A mark that waits
   * has a ring and one with an alarm is square, and its name says both, so neither hangs on the colour alone.
   */
  function rowLane(box, group, range, width) {
    const marked = box.marked && box.marked.who === group.who ? box.marked.keys.join("\u0001") : "";
    const marks = RowViews.marks(group.rows.map((row) => row.ts), range, width, ROW_MARK).map((mark) => {
      const rows = mark.at.map((at) => group.rows[at]);
      const keys = rows.map((row) => row.key).join("\u0001");
      const [waits, alarm] = [rows.some((row) => row.waiting), rows.some((row) => row.alarm)];
      const [first, last] = [rows[0].ts, rows[rows.length - 1].ts];
      const label = `${rowCount(rows.length)} of ${revealed(group.who || "–")}, ${absolute.format(stampOf(first))}${last === first ? "" : ` to ${absolute.format(stampOf(last))}`}${waits ? ", waits for you" : ""}${alarm ? ", alarm" : ""}`;
      return h("button", {type: "button", class: `rows-mark row-stop${waits ? " waiting" : ""}${alarm ? " alarm" : ""}`, "data-stop": `mark:${group.who}:${rows[0].key}`, "data-who": group.who, "data-mark": keys,
        "data-count": String(rows.length), "aria-pressed": String(keys === marked), tabindex: "-1", "--x": mark.x, ...named(label)}, rows.length > 1 ? String(rows.length) : null);
    });
    return h("li", {class: "rows-lane", "data-who": group.who, "data-lane": group.who}, rowQuiet(h("div", {class: "rows-lane-who row-who"}, group.rows[0].sender())), h("div", {class: "rows-track"}, marks));
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object} how drawRowBox()'s how, of which range is [from, to] in seconds.
   * @returns {Object} roomPage() of Timeline: one lane per agent or actor over the range, the one with the newest
   * entry first; the entries of the picked mark stand as lines under the lanes. Those lines take room from the lanes,
   * so the page of lanes holds the lane with the focus, whose mark was picked.
   */
  function rowTimelineView(box, how) {
    const groups = RowViews.groups(box.rows);
    const slim = box.root.getBoundingClientRect().width < ROW_LANE_SLIM_UNDER;
    const name = slim ? ROW_LANE_NAME_SLIM : ROW_LANE_NAME;
    const axis = rowPart(box, box.body, "axis", () => h("div", {class: "rows-axis", "aria-hidden": "true"}));
    const lanes = rowList(box, box.body, "main", "rows-lanes", null);
    const panel = rowPart(box, box.body, "panel", () => h("section", {class: "rows-marked", "aria-label": ROW_MARKED}));
    tinted(box.body, "--rows-name", String(name));
    tinted(box.body, "--rows-mark", String(ROW_MARK));
    const [from, to] = how.range;
    const ticks = slim ? ROW_TICKS_SLIM : ROW_TICKS;
    axis.replaceChildren(...Array.from({length: ticks}, (_, at) => h("span", {}, rowTick(from + ((to - from) * at) / (ticks - 1), to - from))));
    const rows = box.marked ? box.marked.keys.map((key) => box.byKey.get(key)).filter(Boolean) : [];
    if (!rows.length) {
      box.marked = null;
    }
    panel.hidden = !rows.length;
    if (!rows.length && box.frame.parts.has("marked")) {
      syncRows(box.frame.parts.get("marked"), []);
    }
    const width = Math.max(lanes.getBoundingClientRect().width - name, ROW_MARK);
    const made = new Map();
    const lane = (group) => made.get(group.who) || made.set(group.who, rowLane(box, group, how.range, width)).get(group.who);
    const carried = box.byKey.get(box.carried);
    const held = lanes.contains(document.activeElement) ? document.activeElement.closest("[data-lane]") : null;
    const wanted = held ? held.dataset.lane : carried ? carried.who : null;
    const paged = roomPage({key: `${box.words.pager}/lanes`, boxes: [lanes], count: groups.length, gap: 0, redraw: box.redraw, show: wanted === null ? -1 : groups.findIndex((group) => group.who === wanted),
      idOf: (at) => `lane:${groups[at].who}`, node: (at) => lane(groups[at])});
    if (rows.length) {
      const head = rowPart(box, panel, "marked-head", () => h("header", {class: "rows-marked-head"}));
      const list = rowList(box, panel, "marked", box.words.list, ROW_MARKED);
      const foot = rowPart(box, panel, "marked-foot", () => h("div", {class: "rows-column-foot"}));
      const listed = rowPage(box, [list], `${box.words.pager}/marked`, rows, "line");
      head.replaceChildren(h("span", {class: "row-who"}, rows[0].sender()), h("span", {class: "muted"}, rowCount(rows.length)),
        iconBtn("bi-x-lg", "Close the entries of the mark", "btn small ghost", () => {
          rowLaneHeld(box, box.marked);
          box.marked = null;
          box.redraw();
          box.body.querySelector('[data-stops="main"] [tabindex="0"]').focus({preventScroll: true});
        }));
      footFilled(foot, () => (listed.pager ? [listed.pager] : []), list.querySelector("[data-stop]"));
    }
    return paged;
  }
