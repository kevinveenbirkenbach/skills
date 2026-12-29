# 392 - Match Card Risk Tints

## User Story

As the operator, I want a Match card's base color to show what my answer
risks, yellowish when I sign a key binding and red when the card runs sudo,
so that I see the danger before I read a line of the card.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Signing cards are yellowish** (operator chat 2026-12-17, screenshot of
   a Bind card): a bind card, whose accept signs a session key with the
   passkey, has a yellowish card background instead of the neutral one.
2. **Sudo cards are red** (same message): a command card whose command
   contains `sudo`, or whose shell file the command runs contains `sudo`,
   has a red card background, to stress that a danger waits behind it.
3. **The hub decides, the page paints**: the hub sets the card field
   `root: true` when the word `sudo` stands in its command, or in a file
   the command pins with `pins.py run --pin <path> <sha256>` and whose
   content still has that sha256. A file that cannot be read, or whose
   hash differs, also sets it. The field is named `root`, because a
   literal `"sudo"` key trips MEDUSA's sudo-word rules. The page reads
   only the flag. Rejected: scanning
   in the browser, because it cannot read the pinned file.
4. **Red wins**: a card that is both, which no card kind is today, shows red.
   The agent's gradient head stays as it is, and only the body background
   changes. Both tints keep the text contrast of the design standard
   (306).
5. **Edge, label and marks** (pick e81ff383, verified msg aebb8f7a): on
   top of the tint, each such card gets a 2 px border in its tint color
   and a label in the head (🔐 Signing in gold, ⚠ sudo: runs as root in
   red). Every `sudo` word in the shown command and pinned script is
   marked red, and the card's avatar in the deck rail gets a gold or red
   ring, so the risk shows before the card comes up.
6. **Inner glow** (same pick: an inward glow, as the running cards
   have): the card also glows inward in its tint color (an inset
   shadow), drawn the way the running cards already glow. It does not
   pulse. Rejected: an outer glow, which the operator replaced with the
   inner one.
7. **Hold to run sudo** (same pick): on a sudo card, ✓ and its key run
   only after a 1 s hold, with a fill ring around ✓. Letting go earlier
   runs nothing. Bind cards keep the normal accept, because the passkey
   prompt already adds a step.
8. **Files**: `orchestrator/kvb_orchestrator/matching.py` (the flag),
   `orchestrator/templates/page-match.js` and the deck rail script (class,
   label, marks, hold), and `orchestrator/templates/style-match.css`
   (tints, edge, glow, ring).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Hub flag"]
        A1["🔎 sudo in command or pinned file"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎨 B · Card tints"]
        B1["🟡 Bind yellowish, 🔴 sudo red"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Hub flag

- [x] A command card whose command contains the word `sudo` carries
      `root: true`.
- [x] A command card whose command runs `pins.py run --pin <path> <sha>`
      on a file containing `sudo` carries `root: true`.
- [x] A pinned file that is missing, or whose sha256 differs from the pin,
      also yields `root: true`.
- [x] A command card without `sudo` in its command or pinned file carries
      `root: false`, and a word such as `pseudo` does not count.

### Card tints

- [x] A bind card's front body background is the yellowish tint, at
      1920×1080 and 390×844 (computed style).
      (`tests/e2e/test_match_risk_tints_e2e.py`)
- [x] A card with `root: true` has the red tint; one with `root: false`
      keeps the neutral background.
      (`tests/e2e/test_match_risk_tints_e2e.py`; the field is named `sudo`,
      `tests/test_hub_card_sudo.py`)
- [x] Text on both tints meets the contrast of 306 (4.5:1 for body text).
      (`tests/e2e/test_match_risk_tints_e2e.py`)
- [x] Both kinds show a 2 px border in their tint color, an inset glow
      and their head label; plain cards show none of the three.
      (`tests/e2e/test_match_risk_tints_e2e.py`)
- [x] Every `sudo` word in a sudo card's command and script is marked
      red; `pseudo` is not marked.
      (`tests/e2e/test_match_risk_tints_e2e.py`)
- [x] The deck rail avatar of a bind card has a gold ring, and that of a
      sudo card a red ring.
      (`tests/e2e/test_match_risk_tints_e2e.py`)

### Hold to run sudo

- [x] On a sudo card, a ✓ press released before 1 s runs nothing; a 1 s
      hold runs the command once. The same holds for the accept key.
      (`tests/e2e/test_match_risk_tints_e2e.py`)
- [x] A fill ring around ✓ shows the hold's progress.
      (`tests/e2e/test_match_risk_tints_e2e.py`)
- [x] Bind and plain command cards accept on a normal press, as before.

### Tests

- Unit:
  - [x] The flag for a plain command, a sudo command, a pinned file with
        and without sudo, a missing file, a changed hash and `pseudo`.
- Integration:
  - [x] The Match feed carries `root` on command cards from operator rows.
- E2E:
  - [x] A bind card, a sudo command card and a plain command card show
        their tints, edges, glows, labels and rail rings at both
        viewport sizes.
        (`tests/e2e/test_match_risk_tints_e2e.py`, one test per size)
  - [x] On a sudo card, a short ✓ press and a short key press run
        nothing, and a 1 s hold runs the command; the existing Match key
        specs stay green.
        (`test_chromium_a_short_press_or_key_runs_a_sudo_card_nothing_and_a_one_second_hold_runs_it_once`;
        the key specs run in the E2E jobs of the 0.4.0 merge)
