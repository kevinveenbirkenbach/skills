# 004 - Radio Set

## User Story

As the operator of many parallel agents, I want the Orchestrator radio
to work like a minimalist marine VHF set, with every setting at hand, a
filterable log and speech only when the host has CPU to spare, so that I hear
that someone transmits without the speech engine loading a busy host.

## Decisions (operator-confirmed 2026-11-12; do not re-litigate)

1. **CPU gate on the server**: `/api/tts` renders an uncached line only while
   the latest host CPU sample of the W4 resource feed (`samples.jsonl`, at
   most 120 s old) is below the threshold; a cached line is always served;
   otherwise it answers 503 with the reason `busy`, or `unknown` without a
   fresh sample. Rejected: a gate only in the browser (another tab or an old
   page still renders), browser `speechSynthesis` (same host CPU, other
   voices), rendering held-back speech later (stale).
2. **Noise burst**: when no speech plays, the page plays a squelch-tail noise
   burst made by WebAudio in the browser (band-passed white noise, about
   0.6 s, at the tone's volume and squelch); no server request. Rejected: a
   recorded sound file.
3. **Modes**: Auto (speech below the threshold, otherwise the burst), Quiet
   (the burst only, never speech), Silence (no sound except the procedure
   word of decision 4; bubbles and log only). Default Auto.
4. **Procedure words**: for MAYDAY, PAN-PAN and SÉCURITÉ the procedure word,
   spoken three times in the sender's voice, always sounds, in every mode and
   under load; under load or in Quiet the burst replaces the rest of the
   message. The word line is the same text every time, so after its first
   render per voice it is a cache hit.
5. **Settings in the panel**: mode, volume per tone, squelch, read-aloud
   filters (classes, agents) and the internet radio station are radio-set
   buttons and controls in the radio panel; the radio section leaves the
   settings dialog. They live per browser, without a passkey. Rejected: signed
   hub settings (one passkey per button press).
6. **Threshold**: adjustable in the panel, 30 to 90 % in steps of 10, default
   50 %; a signed hub setting `speech.threshold`, since the server enforces
   it. Rejected: a fixed 50 %. Widened to 0 to 100 % by Morse decision 5.
7. **Log**: tabs Sent (from the operator), Received (to the operator or to
   all) and All (every radio row the hub logs); filter chips class, sender,
   recipient and agent plus text search, combined with AND, newest first.
   Rejected: Received as all agent traffic.
8. **Look**: one faceplate inspired by a marine VHF set, functional and
   minimalist: a display line (class, mode, CPU, TX/RX lamp), a row of mode
   buttons, sliders as knobs, a PTT send button; palette tokens, light and
   dark, no textures. Rejected: a full VHF set with dual watch, scan and DSC
   (high effort, no gain).
9. **Order**: builds on W4's resource feed; implementation starts once W4 is
   on master.
10. **Silence scope** (operator-confirmed 2026-11-13): Silence mutes only the
    radio set (speech, bursts, alert beeps); the procedure word of decision 4
    still sounds, and music and the internet station keep playing. Rejected:
    Silence also pauses music and the station (not part of 004's scope);
    Silence also mutes the procedure word (an emergency call could go
    unheard).
11. **Short windows** (operator-picked 2026-11-14): a window too short for
    the two-column radio uses the stacked phone flow instead of a further
    packed tier: `#main` keeps its full height under the header, the radio
    sits in the page flow above it and the page scrolls; "only History
    scrolls" holds only on the two-column side. The two-column side needs,
    measured in all six states in Chromium and Firefox with MAYDAY: 45rem
    (720 px) high from 80rem (1280 px) wide, 46.5rem (744 px) from 61rem
    (976 px) wide and 61rem (976 px) from 48rem (768 px) wide. Rejected: one
    height for every width (61rem would stack a 1366 × 768 laptop, 44rem
    misses the Orbit stage under MAYDAY by up to 20 px), a third packed tier.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
        P2 -- "🤖 yes" --> P3{"📊 W4 on master?"}
        P3 -- "⏳ no: wait for the unify" --> P3
    end
    P3 -- "🟢 yes" --> A1
    subgraph A["🛡️ A · Server gate"]
        A1["🧩 CPU gate in /api/tts, gate state in /api/state, signed threshold"] --> A2{"🧪 Unit and HTTP tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🔊 B · Sound"]
        B1["🎚️ Noise burst, modes, procedure words"] --> B2{"🧪 Tests green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"👂 Operator listens: fits?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["📻 C · Panel"]
        C1["🎛️ Faceplate, settings into the panel, threshold control"] --> C2{"🧪 e2e at 1920, 1366, 390 green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"🖼️ Screenshots: operator fits?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1
    subgraph D["📜 D · Log"]
        D1["🗂️ Sent, Received, All, chips, search"] --> D2{"🧪 Tests green?"}
        D2 -- "🔴 no: fix" --> D1
        D2 -- "🟢 yes" --> DF{"🖼️ Screenshots: operator fits?"}
        DF -- "✏️ changes" --> D1
    end
    DF -- "👍 fits" --> E1["🏁 Review, security scan, unify gate, commit and master on the operator's word"]
```

## Acceptance Criteria

### Server gate

- [x] `POST /api/tts` with an uncached line answers 503 `{"reason": "busy"}`
      while the latest `samples.jsonl` row has `cpu` >= the threshold, and the
      fake Piper records no call.
- [x] Without a sample younger than 120 s it answers 503
      `{"reason": "unknown"}`, and the fake Piper records no call.
- [x] A cached line answers 200 whatever the CPU.
- [x] Below the threshold an uncached line renders as before.
- [x] `GET /api/state` carries `speech.gate` with `threshold`, `cpu` and
      `open`.
- [x] `speech.threshold` accepts only 30 to 90 in steps of 10, default 50,
      and changes only with a valid passkey signature (0 to 100 since
      Morse decision 5).

### Sound

- [x] Auto below the threshold: the page plays the spoken line; on a 503 it
      plays the burst once and does not retry that row.
- [x] Quiet: the page sends no `/api/tts` request except for procedure-word
      lines, and every row plays the burst.
- [x] Silence: no audio node starts except for a procedure-word line.
- [x] The burst is WebAudio noise of 0.4 to 0.8 s at the tone's volume times
      the squelch, and it sends no network request.
- [x] A MAYDAY, PAN-PAN or SÉCURITÉ row requests its procedure-word line
      first, in every mode; the second such line for the same voice is a
      cache hit with no Piper call.

### Panel

- [x] The display line shows class, mode, CPU % and a TX/RX lamp that is lit
      while sound plays.
- [x] Auto, Quiet and Silence form one button group (`aria-pressed`); a press
      changes the mode without a passkey and survives a reload.
- [x] Volume per tone, squelch, the read-aloud filters for classes and
      agents, and the internet station sit in the panel; the settings dialog
      has no radio section.
- [x] The threshold control asks for the passkey once per change and shows
      the server's value.
- [x] At 1920, 1366 and 390 px the panel has no horizontal scroll, in the
      light and the dark palette.

### Log

- [x] Tabs Sent, Received and All show their counts; Received holds exactly
      the rows addressed to the operator or to all.
- [x] The chips class, sender, recipient and agent and the text search
      combine with AND; one control clears them all.
- [x] Rows run newest first with time, direction, class badge,
      sender → recipient and text; a click opens the full message.
- [x] Tab, chips and search survive a reload in the same browser.

### Layout and history rows (operator 2026-11-14)

- [ ] ~~The radio shows a Device card on the left (display line, Auto, Quiet
      and Silence, the six level sliders one per row with label, slider and
      value, a test button on the four tone rows and on Squelch, which plays
      the burst of a radio row, none on the speech threshold (operator
      2026-11-17), the internet stations folded in a details) and,
      on the right, the Speak card above the History card.~~ superseded by
      252 (operator pick 2026-12-09)
- [x] Every knob label starts at the same x position (one label column).
- [x] At 1920, 1366, 960 and 390 px the document's `scrollWidth` is at most
      `innerWidth`, and no element of the radio reaches outside its card.
- [x] In the Stream view inside the radio only the history row list has
      `scrollHeight` above `clientHeight`, with `overflow-y: auto`,
      `scrollbar-width: thin` and a `scrollbar-color` from the palette;
      `#main` carries a palette `scrollbar-color` as well, so Firefox draws
      no light scrollbar beside a squeezed view.
- [ ] ~~At 390 px the cards stack in the order Device, Speak, History and the
      page scrolls; on the two-column side of decision 11, tablets included,
      the Device card sits left and the Speak card above the History card on
      the right, with the radio bar above Speak.~~ superseded by 252
      (operator pick 2026-12-09)
- [ ] ~~On the two-column side the open radio takes at most 46vh. At
      1280 × 720, 1366 × 768, 1440 × 900, 1536 × 864, 1920 × 1080,
      1024 × 768, 1680 × 1050, 820 × 1180, 768 × 1024 and at the band
      edges 800 × 976, 960 × 976, 976 × 744, 1024 × 744 and 1366 × 720, in
      the two-column layout, in the Stream view and in the Orbit fit view,
      idle, with
      the internet radio fold open on three stations, with a recorded voice
      note attached, while the radio speaks a real reading and under the
      MAYDAY banner with a short and with a 295-character text: `#main` is
      at least
      `0.54 × innerHeight − top of the radio spot` px high (what the old
      46vh spot cap left), the document is no wider and no taller than the
      viewport, the history list is the only scroller inside the radio and
      at least 60 px high with two whole rows, the Device and Speak cards
      show whole, the Orbit stage keeps at least 12 % of the viewport
      height, and the centre of every visible control, the RX/TX lamp, the
      CPU field and the Device title resolves by `elementFromPoint` to
      itself.~~ superseded by 252 (operator pick 2026-12-09)
- [x] The internet radio fold opens its stations as a popover anchored to
      the fold toggle and off the layout flow, at most `min(12rem, 28vh)`
      high and scrolling inside itself beyond that. It opens upward over
      the level sliders when the room above holds it and downward
      otherwise, and never grows past the room on its side, so its box
      stays inside the viewport and inside every clipping ancestor, in the
      spot and on the Home tiles at every width, and it shows at least one
      whole station row. The global menu handlers close it like every
      `details.menu`: Escape and a click outside close it. A menu hands the
      focus back to its toggle only when the focus was inside it; a click
      elsewhere never moves the focus, and a History tab or chip keeps the
      focus across the redraw its click causes. The controls the popover
      covers while open are the only ones exempt from the centre check.
- [x] An attached voice note sits in the composer row: beside the message
      field in the packed layout, beside Record and PTT otherwise; it never
      takes height from the history list. In the packed layout a Play/Pause
      button of at least 24 × 24 px plays it in place of the native player,
      and the Attach checkbox keeps the visible label "Attach".
- [ ] ~~The speaking caption covers no control and no lamp: in the packed
      layout it shows over the class and mode fields of the display, between
      the RX/TX lamp and the CPU field, names the speaker without the word
      "speaking", keeps the spoken line at least 4rem wide with an ellipsis,
      and its Stop speaking button stays clickable at 24 × 24 px.~~
      superseded by 252 (operator pick 2026-12-09)
- [ ] ~~Under the MAYDAY banner the open radio keeps the `#main` floor and the
      12 % Orbit stage: in the packed layout a fit view
      with the open radio pads `#main` by 12 px and the shell bottom by
      16 px instead of 24 px and 32 px.~~ superseded by 252 decision 4 (no
      radio panel opens above a view)
- [x] The banner keeps one line at any
      text length: the text ends in an ellipsis, carries the full text in
      its title and in the alert region, and Cancel mayday stays visible.
      The state poll redraws the banner only when the MAYDAY changes: an
      unchanged MAYDAY causes no mutation in the alert region and keeps the
      focus on Cancel mayday, and a changed text replaces the banner
      content once, so it is announced once.
- [ ] ~~On the two-column side up to 66rem (1056 px) high, and below 56rem
      (896 px) wide at any height, the radio packs
      tighter instead of scrolling: the display sits in the Device head row,
      the six level sliders keep one 24 px row each, the Speak card holds
      title, star, channel and recipient in one row (DOM order equals screen
      order) and message, voice note, Record and PTT in the next (the
      channel hint moves into the channel's title), and the History search
      sits in the History head row, each where its card is wide enough; a
      narrower card wraps them into the next rows. The History filter chips
      wrap beside the Clear filters button, never above it.~~ superseded by
      252 (operator pick 2026-12-09)
- [ ] ~~Below 48rem wide and below the heights of decision 11 every view, fit
      or not, gives the view below the stacked radio the full height under
      the header: the page scrolls, the Orbit stage keeps at least 24 % of
      the viewport height, the page never scrolls sideways, the History
      chips never overlap its tabs or search, and every radio control
      resolves to itself once page scroll brings it into view. At 800 × 600,
      1024 × 600, 1280 × 600 and 1366 × 657 this holds in the six states.~~
      superseded by 252 (operator pick 2026-12-09)
- [ ] ~~A closed radio spot takes no box at any width, and closing it in a
      fit view gives the Orbit stage its height back.~~ superseded by 252
      decision 4 (there is no radio spot to close)
- [x] Every history row has the same height, below two text lines, with
      `white-space: nowrap`; a long text shows an ellipsis (`scrollWidth`
      above `clientWidth`) and every row keeps at least 30 px of text.
- [x] The reader and acknowledger avatars of a row sit after the text inside
      the row box and overlap each other with at least 10 px of each face in
      view; a History card wider than 34rem shows at most eight faces and
      `+N` for the rest, a narrower one at most three and `+N`.
- [x] A click on a row opens the hub popup with the full text, sender,
      recipient, class, time and every reader with name, read time ("read
      about" for a sighting, "read, time unknown" without one) and
      acknowledgement, without a stray text node.
- [x] A redraw of the History card patches it in place: rows keep their
      node by a key unique in the log (the ledger id of a sent row, else
      time, sender and the occurrence index among rows of the same time and
      sender), and tabs and chips keep theirs, so a focused row button or
      tab keeps the focus across new radio rows and the minute tick, Enter
      on it opens its own message even beside a twin of the same time and
      sender, and a redraw that changes no tab fires no `focusin`. When a
      filter, search or time range removes the focused row, the focus moves
      to the nearest remaining row, else to the list.
- [x] Copy in the popup writes the full message text through
      `navigator.clipboard.writeText`; the button's text and accessible name
      turn to "Copied" or "Not copied", and a polite status region inside the
      popup says the result in words.
- [x] Reply closes the popup and prefills the Speak card of the same radio:
      channel Post, recipient the sender, focus in the message field. A row
      of a pinned Home tile fills the composer of that tile, else a pinned
      Home Speak or Radio tile.
- [ ] ~~Such a row opens the radio spot only when Home holds no composer.~~
      superseded by 252 decision 4 (it opens the Radio tab then)
- [x] Esc and a click outside the popup close it.
- [x] The whole radio, the Device card, the Speak card and the History card
      each carry a Home star (`radio`, `radio-device`, `radio-speak`,
      `radio-log`) that covers no control.
- [x] Each pinned part renders on Home as a live instance without ids or
      stars of its own: a new radio row appears in the pinned History and
      Radio tiles without a reload, and a mode pressed in the pinned Device
      tile shows in every radio display.
- [x] The pinned whole radio carries the Read aloud filters and Cancel
      mayday of the spot; Cancel mayday lifts an active mayday from Home
      after the confirmation and the passkey.
- [x] A new pin gets its panel's own size: Radio 12 × 7, Device 6 × 6,
      Speak 6 × 5, History 6 × 5 cells. At that size and after a resize to
      12 × 9, 5 × 7, 7 × 6 and 8 × 4 cells, a pinned History or two column
      Radio tile at 1920, 1366, 960 and 390 px has the history list as its
      only scroller, inside the tile and at least two rows high, and a
      Device or Speak tile has none; a Radio tile at 390 px stacks its cards
      and scrolls its tile body as its only scroller, its list unscrolled.
- [x] Every composer keeps its own draft, recording, voice note and Attach
      box: a new composer starts empty, a send from one never clears
      another's recording, and Record in one composer stops a recording
      running in another, whose transcript and note stay in that other one.

### Tests

- **Unit**: gate busy, unknown, cache hit and open; threshold validation;
  procedure-word lines from `phrasing.py`; every case with a negative
  control.
- **Integration**: hub HTTP tests with a fake Piper and a fake
  `samples.jsonl`: 503 and no Piper call under load, 200 for a cache hit,
  `speech.gate` in `/api/state`.
- **E2E**: Playwright in Chromium and Firefox at 1920, 1366 and 390 px: mode
  buttons, burst through a spy on the AudioContext, procedure word under
  load, the settings dialog without a radio section, the log tabs and
  filters; `tests/e2e/test_radio_layout_e2e.py` measures the layout, the
  popup, Copy, Reply, the Home tiles and the fit view at 1920, 1366, 960
  and 390 px, the open radio in Stream and Orbit at the nine screen sizes,
  the five band-edge sizes and the four short sizes of the layout criteria,
  each against the contract of its side of decision 11, in six
  states on the real code paths (idle, stations open, a recorded voice
  note, a real reading through the mocked synthesizer, MAYDAY banner with a
  short and a long text) after the view transition settles;
  `tests/e2e/test_radio_focus_e2e.py` measures the station popover's
  placement, whole rows, Escape and outside click in the spot and on the
  Home tiles at 1366, 1280 and 390 px, and where the focus lands
  after mouse presses on a History tab and on blank `#main` with Day/Night
  or the stations open at 1366 and 390 px in both browsers, the focus on
  a keyboard-focused row button and tab across new rows and a forced minute
  tick, focus and Enter on two rows of the same time and sender, the focus
  of a row a filter or the search removes, and the banner's alert region
  across two polls with an unchanged and a changed MAYDAY at 1366 px in
  both browsers, and drives
  two composers, Reply and Cancel mayday from Home copies in Chromium at
  1366 and 390 px.

## Morse

### Decisions (operator-confirmed 2026-11-15; do not re-litigate)

1. **Morse mode**: a fourth mode beside Auto, Quiet and Silence. In Morse
   every row the read-aloud filters pick is keyed in Morse by WebAudio,
   always whole with no cap: the class prosign, then DE and the sender's
   clear name (never its session id), then the full text without the hub's
   message mark. The prosign stands in for the procedure word of decision 4;
   the hub renders no speech line, so the CPU gate does not apply. Stop
   speaking cuts the keying at once, and a mode change cuts it and replans
   the row. A row of a higher class (MAYDAY, then PAN-PAN, then SÉCURITÉ)
   arriving while a row keys cuts that row, which keys again whole after it,
   so a MAYDAY never waits behind a long message (skeptic finding, open for
   operator feedback). Rejected: a capped text, the spoken procedure word
   before the keying. Out of scope: Gibberlink and a fallback selector (a
   later item).
2. **Prosigns**: one table in `radioset.js`, open for operator feedback:
   MAYDAY keys SOS as one sign, PAN-PAN "PAN PAN", SÉCURITÉ "SECURITE",
   broadcast and newsletter CQ, post KA as one sign, and a call the called
   stations' clear names in place of a prosign, so it keys
   `<called> DE <sender> <text>`. Letters are case-folded; A, O and U with
   umlaut and the other accented letters with a Morse code of their own key
   that code, any
   other accented letter keys its base letter, and every other character
   without a code is skipped.
3. **Speed**: a hub setting `morse.wpm`, whole numbers from 5 to 40, default
   20, saved without a passkey since no server gate depends on it, and set
   in the radio gear beside the read-aloud filters, shown as
   `<n> WPM (<n × 50> dots/min)`. Timing after PARIS: a dot lasts
   1200 / WPM ms, a dash 3 dots, the gap inside a letter 1, between letters
   3 and between words 7. A page loaded before the speed existed keeps the
   saved speed when it saves other settings.
4. **Pitch**: each sender keys its own stable tone from 550 to 850 Hz,
   picked by the same sha256 slot of its directory key that picks its voice
   (`engines.slot`), so there is no second agent mapping; every radio row
   of `/api/state` carries it as `pitch`, beside `speaker` (the clear name)
   and `called` (the called stations' clear names). Rejected: an agent table
   in the browser, one fixed 700 Hz tone.
5. **Threshold 0 to 100 %**: decision 6 widens to 0 to 100 % in steps of 10,
   default 50 %. The gate is open while the CPU lies below the threshold;
   at 100 % it is always open, also without a fresh CPU sample, and at 0 %
   never. The threshold label reads "speak while CPU < X %", "always" at
   100 % and "never" at 0 %. Stored values from 30 to 90 stay valid.

### Morse Acceptance Criteria

- [x] Auto, Quiet, Silence and Morse form the mode group (`aria-pressed`);
      Morse survives a reload and the display line shows "Morse".
- [x] In Morse a row of every class plans exactly one Morse step with its
      prosign of Morse decision 2, `DE <speaker> <text>` and the row's pitch,
      whether the hub speaks or not; the page sends no `/api/tts` request;
      the read-aloud filters hold and a MAYDAY always keys.
- [x] "PARIS" at 20 WPM lasts 50 dot units of 60 ms, 3000 ms with the
      closing word gap; a dot lasts 240 ms at 5 WPM and 30 ms at 40 WPM.
- [x] SOS keyed as one sign lasts 30 dot units, keyed as letters 34.
- [x] A text of 1000 characters keys whole: one sine oscillator at the
      row's pitch, its scheduled stop at the end of the whole timeline.
- [x] Stop speaking stops the oscillator at once and puts the TX/RX lamp out;
      a mode change while keying stops it and plays the new mode's plan.
- [x] A MAYDAY arriving while a post keys stops that oscillator at once,
      keys next, and the post waits in the queue to key again whole; a
      PAN-PAN or a post arriving while a MAYDAY keys waits for its end.
- [x] `morse.wpm` accepts only whole numbers from 5 to 40, default 20;
      a bool, a float, a string, an extra key or a missing value is refused
      with a ToolError (400); a save needs no passkey, survives a reload, and
      a settings sheet without `morse` keeps the saved speed.
- [x] The radio gear holds a Morse speed slider from 5 to 40 in steps of 1
      whose label `<n> WPM (<n × 50> dots/min)` follows the drag and is
      saved on release.
- [x] Every radio row carries `pitch` from 550 to 850 Hz, the same for the
      same sender and equal to `engines.pitch_of(source)`, `speaker` with the
      clear name and `called`; 200 senders spread over at least 120 pitches
      from below 575 to above 825 Hz; voice and pitch both take
      `engines.slot`.
- [x] `speech.threshold` accepts 0 to 100 in steps of 10; at 100 the gate
      is open with any sample and without one; at 0 it is shut, busy with a
      sample and unknown without; stored values 30 to 90 load unchanged.
- [x] The threshold slider runs from 0 to 100 in steps of 10 and its label
      reads "speak while CPU < X %", "always" at 100 % and "never" at 0 %.
- [x] At 1920, 1366 and 390 px in Chromium and Firefox the Morse mode, the
      gear with the speed and the keying caption cause no horizontal scroll.

### Morse Tests

- **Unit**: `tests/test_hub_morse.py`: PARIS timing at three speeds, case
  folding, umlauts and skipped characters, SOS as one sign, the speed label,
  the plan of every class with its prosign, DE with the clear name, the
  whole text, the filters, the threshold labels, and in a vm sandbox of
  `page-speech.js` with `page-morse.js` the oscillator at the row's pitch
  and speed, Stop and a mode change; the pitch range, spread and shared
  slot; `morse.wpm` validation and `completed`.
  `tests/test_hub_speech_gate.py`: thresholds 0 to 100, the gate at 0 and
  100 %, stored values 30 to 90.
- **Integration**: hub HTTP tests: `morse.wpm` refused out of range, saved
  without a passkey, kept by a sheet without it; `/api/state` rows carry
  `pitch`, `speaker` and `called`.
- **E2E**: `tests/e2e/test_radio_set_e2e.py` in Chromium and Firefox at
  1920, 1366 and 390 px: Morse pressed, the speed slider and its label, the
  saved speed, one sine oscillator at the sender's pitch and no `/api/tts`
  request, Stop cuts it; screenshots `<browser>-<width>-radio-morse-keying`
  and `-stopped` under `E2E_OUT` for operator feedback; the faceplate step
  checks the four modes and the threshold slider from 0 to 100.
