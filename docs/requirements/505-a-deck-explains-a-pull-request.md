# 505 - A Deck Explains a Pull Request

## User Story

As the operator, I want a comic deck that explains a pull request in plain words, with real
lines of the change and all marks, so that I and others understand it without reading code.

## Decisions (operator-confirmed 2026-12-29, answers `ae8bd572565ed971`, `09d1463655c360da`; do not re-litigate)

1. **Two languages**, German and English.
2. **A traffic light that fills itself.**
3. **A small quiz at the end.**
4. **All marks**, architecture, design and autonomy among them.
5. **A finished set of pictures**, new ones only when a scene is missing.
6. The film for a pull request is requirement 549, the upload is requirement 550.

## Norms

- **WCAG 2.2 level AA**.
- **EU AI Act, article 50**: text and pictures made by AI are marked. Its text was not read for this
  document; the legal check reads it before the merge.

## Decisions of the agent (points 5 and 6 confirmed by the operator 2026-12-31, answer `8902c0c9396285a9`)

1. **Skill `kvb-create-deck`**, built from the generator that made the two decks of 29 December.
   One text file goes in, one HTML file comes out that works without a network.
2. **Every excerpt is cut from the real diff.** A line that is not there stops the build.
3. **Marks come from the runs and the stamp of the review**, never by hand. What nobody measured
   reads "not measured".
4. **Pictures**: the raccoon for everything outside Infinito.Nexus, the beaver Fino only for
   Infinito.Nexus. They lie in the repository of pictures and are named by their sum.
5. **For large pull requests by itself**, from 400 changed lines on, and for every other one on
   a click.
6. **Autonomy stands beside the score** and does not count into it. The pull request that
   proposed the mark is closed, so its check is part of this work.
7. **Nothing private gets in**: a search for sign-in data runs over the finished deck, and an
   open weakness is never named.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎞️ A · Deck"]
        A1["📝 Text file for one pull request"] --> A2["✂️ Lines from the real diff"]
        A2 --> A3["🚦 Marks from the runs"]
        A3 --> A4["🖼️ Pictures and quiz"]
        A4 --> A5{"🧪 Tests green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1["📸 Deck shown in both languages"]
    B1 --> B2{"💬 Operator feedback?"}
    B2 -- "✏️ changes" --> A1
    B2 -- "👍 fits" --> D1["🏁 Review, commit card, hand-over"]
```

## How it is built

- `skills/kvb-create-deck/scripts/deck.py` is the one command. The words of a deck stand in its
  content file alone, the words every deck has in `content/frame.yml`.
- The diff, the score blocks of the commits, the review stamp and the runs are read with the
  programs of `kvb-check-score`, `kvb-code-review` and `kvb-ci-observe`, and kept as a record
  beside the deck, so that it can be built again without a network.
- The search for sign-in data is the one of `kvb-check-leaks`. It reads each text as
  written, then the finished page as it is and as a reader sees it, with its lines of code.
- The light is green only when the head commit has a gate line and its review stamp is clean. A
  green run beside the gate line alone gives the middle colour and the words that nobody reviewed
  it. An earlier commit lends the head no mark and no light. Proof: `TestMarks`.
- A value of another kind than its field, such as a number for a text, stops the build and names
  file and field. Proof: `TestLostWords`.
- A run counts only when it belongs to a workflow file of the repository itself on that commit, never
  one of a fork. Proof: `TestPullRequest`.
- Every deck names by itself that its text and pictures are AI generated, in both languages, on the
  first slide, at the foot and on paper. `checked` adds the name of a person who read it; nothing
  takes the line away. Proof: `TestOrigin` and `tests/e2e/test_deck_e2e.py`.
- The page may run its one style and its one script alone, each named by its sum. Proof: `TestPolicy`.
- A refused deck leaves neither a page nor the diff behind, not even those of an earlier build.
  Proof: `TestPullRequest`.
- It follows the light or the dark look of the computer, and a browser test measures the contrast of
  every text in both.
- Shown on pull request 185 (one line, `content/185-more-time.yml`) and 175 (50 files,
  `content/175-three-messages.yml`).

## Acceptance Criteria

- [x] One command makes a deck from the number of a pull request and a text file.
  Proof: `tests/test_create_deck.py`, `TestPullRequest`.
- [x] A changed or invented line in an excerpt stops the build and names the line.
  Proof: `TestExcerpt`.
- [x] Both languages have the same slides, and a missing translation stops the build.
  Proof: `TestLanguages`.
- [ ] The marks equal those of the review stamp; a missing one reads "not measured".
  Reason: the stamp of `kvb-code-review` holds the verdict and no mark. The review on a deck equals
  the stamp; the marks are the ones typed into the score block of the head commit, and nobody
  compares them with a measurement. That a missing one reads "not measured" is proven: `TestMarks`
  and `TestPullRequest`.
- [x] The deck opens without a network and asks no other server.
  Proof: `tests/e2e/test_deck_e2e.py`; the page forbids every address by its own policy.
- [x] The quiz has three questions, works by keyboard and explains a wrong answer.
  Proof: `TestQuiz` and `tests/e2e/test_deck_e2e.py`.
- [x] Every AI picture carries its mark in the picture and in the data of the file.
  Proof: `TestPictures`, with stand-in pictures: no real one was at hand.
- [x] A deck with planted sign-in data is refused.
  Proof: `TestNothingPrivate`.

### Tests

- [x] **Unit**: cutting lines, missing translation, missing mark, planted sign-in data.
  Proof: `tests/test_create_deck.py` and `tests/test_create_deck_page.py`.
- [x] **Integration**: a deck from a recorded pull request, compared slide by slide.
  Proof: `TestExamples`, with the record of pull request 185. It compares the values the change
  gives (counts, marks, light, checks); the sentences of a content file are not copied into a test.
- [x] **E2E**: walk through a deck wide and narrow, by keyboard, in both languages.
  Proof: `tests/e2e/test_deck_e2e.py`.

### Open

- [ ] The sums of the finished pictures stand in `content/frame.yml`. Reason: the pictures were
  not at hand, so every role is a plain area until somebody enters them.
- [ ] A deck on a click (point 5). Reason: the click belongs to the hub, which this work does
  not touch; the skill names the 400 lines itself.
- [ ] Article 50 of the EU AI Act was read. Reason: the legal check before the merge does it.
