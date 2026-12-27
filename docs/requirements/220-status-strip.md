# 220 - Status Strip

## User Story

As the operator, I want the status strip to show plain values first and the
trend, a plain-language reading and the full chart only when I ask, so that
the frame stays calm and the detail is one click away.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Separate fields**: Live, date and time, the sun line (from 219) and
   each metric are their own fields of the strip, icon plus value.
2. **Value → popover → chart** (operator pick): a click on a field opens a
   small popover with a 24 h sparkline and one plain sentence ("GPU 91 %,
   high for 2 h"); its Details link opens the metric's full chart under
   Resources with window, average, peak and that metric's settings.
   Rejected: straight to the chart, keeping today's table panel.
3. **Settings where they belong**: which fields show and their window move
   into the Details view of Resources; the strip keeps no table panel.
4. **Placement**: a popover opens toward the free side of the screen and
   stays inside the window at every width; at 390 px it is a bottom sheet.
5. Follows the [design rules](../design-rules.md).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📊 A · Strip"]
        A1["🧩 Fields: Live, date, sun, metrics"] --> A2["💬 Popover: sparkline + sentence"]
        A2 --> A3["📈 Details: full chart under Resources"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Strip

- [x] Live, date and time, the sun line and each chosen metric are separate
      fields (`index.html.j2` #updated, #strip-date, #sky-note, #rates;
      `page-dom.js` tick, `page-rates.js` stripField, one field per chosen
      metric; `tests/test_hub_status_strip.py` TestStripMarkup,
      `tests/test_hub_surface.py`). The table panel is gone from the strip;
      which fields show, the unit and the window sit in the Details card of
      Resources (`page-metric.js` metricCard).
- [x] A click on a metric opens a popover with a 24 h sparkline and one
      sentence built from the samples (level, how long, trend)
      (`page-rates.js` stripPopBody, stripSpark, fetchStripDay;
      `stripfields.js` sentence, reading, series; the sentence is proven by
      `tests/test_hub_status_strip.py`, the click runs after the install).
- [x] Details in the popover opens that metric's chart under Resources
      (`page-metric.js` openMetric, drawMetricCard, metricDetailChart on
      `page-resources.js` resourceFrame, resourceScale, resourceLines; runs
      after the install).
- [x] The popover never leaves the window at 1920, 1366 or 390 px; at 390 it
      is a bottom sheet (`stripfields.js` place, `page-rates.js`
      placeStripPop and openStripPopSheet; the placement at the three widths
      is proven by `tests/test_hub_status_strip.py` TestPopoverPlace, the
      sheet runs after the install).

### Tests

- Unit:
  - [x] the sentence for rising, falling, steady and high-for-long samples,
        and its negative control (a flat series never reads "rising")
        (`tests/test_hub_status_strip.py` TestStripSentence).
- Integration:
  - n/a: the samples already reach the page through the snapshot.
- E2E:
  - [x] Chromium at 1920, 1366 and 390: fields present, the popover inside
        the window, Details lands on the metric's chart
        (`tests/e2e/test_status_strip_e2e.py`, runs after the install).
