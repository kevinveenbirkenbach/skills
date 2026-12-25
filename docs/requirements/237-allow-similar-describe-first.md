# 237 - Allow Similar: Describe First

Source: operator 2026-12-04 ~20:52, screenshot of "Allow similar
commands": the command shows three times (preset cards, chip line,
sentence), the assistant is a third column printing word classes
("literal literal … word literal") and token counts, it could not offer
the operator's actual wish "allow every read-only API call", and the
✅/❌ examples are cut off. Refines 202 (sentence dialog) and 203 (allow
assistant); their other decisions stay.

## User Story

As the operator, I want to say in plain words what should be allowed, see
the rule and its examples at once, and get a safe read-only rule offered
when it fits, so that allowing similar commands takes one look and one
signature.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Describe first, one column** (card 4672802d): at the top one sentence
   "What should be allowed?" in plain words, filled by the assistant and
   editable as text; directly below the rule sentence of 202 with its
   ✅/❌ examples, never cut off; then the presets of 164 as small tabs
   Narrow · Recommended · Wide; the chip line of 202 only behind
   "Adjust words", the expert fold stays; at the bottom applies to, expiry
   and Sign. The command shows once. Rejected: preset cards with a banner,
   presets only.
2. **Assistant in plain words** (card 8b46e48f): the assistant of 203 moves
   into the sentence field (✨); its answer is one sentence, the resulting
   rule as a sentence and ✅/❌ of what changes against the current rule,
   with one "Use this" button; no word classes, the token count only in a
   tooltip. It may propose wider patterns, but only from the hub's safe
   classes (for example ‹any API path› with the method fixed to GET); it
   still only suggests, the operator signs. Rejected: today's panel with
   internals hidden, no assistant.
3. **Built-in read-only catalogue** (card 336be38b): the hub knows per tool
   the forms that only read (for example `gh api` with GET, `gh pr|run|
   issue view|list`, `git log|show|status|diff`, `ls`, `cat`); when the
   command matches, a "👁 Read-only" tab comes first and the assistant may
   pick it. The catalogue lives in the hub settings and can be extended;
   each entry names its refusals (for example `-X POST`, `--method PATCH`,
   a body on a non-GET). Rejected: assistant only, static rules in
   `.claude/settings.json`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🪄 A · Dialog"]
        A1["📐 One column, sentence first, tabs"] --> A2["✨ Assistant in the sentence field"]
        A2 --> A3["👁 Read-only catalogue and tab"]
        A3 --> A4{"🧪 Unit, integration and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] The dialog is one column; the command's words show once outside the
      "Adjust words" fold.
- [x] The rule sentence and up to two ✅ and two ❌ examples are fully
      visible at 1366 and 390 without scrolling inside the dialog.
- [x] The presets show as tabs, the read-only tab first when the catalogue
      matches (`page-allow.js` allowTabs, `tests/test_hub_allow_dialog.py`).
- [x] The assistant's answer shows no word class names; its "Use this"
      sets the rule and recounts it; the token count is in a tooltip
      (`page-allow.js` allowDescribe, allowProposal).
- [x] A read-only rule for `gh api -X GET search/code …` allows
      `gh api -X GET repos/x/y/pulls` and refuses `gh api -X POST …` and
      `gh api --method PATCH …` (`readonly.py` DEFAULTS,
      `tests/test_allow_readonly.py`).
- [x] The two gh forms answer only for what a list allows: GitHub as the
      host, GET as the method, read options, an `Accept` header of a GitHub
      media type, field values gh reads from no file and jq words that
      compute from the answer alone. So no such call shows an environment
      variable, sends a file or reaches another host; a word off the list
      asks the operator (`gh_calls.py` problem(), `tests/test_gh_calls.py`).
- [x] They answer for no call outside the sandbox and for none that runs
      with another gh login than the agents' own: the hook sends both to the
      hub as raw asks, which no form and no rule covers
      (`permission_hook.py` summary() and other_login()).
- [x] The assistant cannot set a pattern outside the safe classes; such a
      reply is refused with a message (`assisting.py` reply_of).

### Tests

- Unit:
  - [x] the catalogue match and its refusals, the tab order, the sentence
        field, with a negative control (a write form never matches
        read-only) (`tests/test_allow_readonly.py`,
        `tests/test_hub_allow_dialog.py`).
- Integration:
  - [x] `/api/rules/suggest` with the read-only class: counts and the
        regex refuse every write method (`tests/test_allow_readonly.py`
        TestSuggestReadonly).
- E2E:
  - [x] Chromium at 1366 and 390: open the dialog on a `gh api -X GET`
        ask, the 👁 tab is first, examples visible, "Use this" of a
        suggestion fills the rule, Sign stays the operator's
        (`tests/e2e/test_allow_describe_first_e2e.py`; runs after the
        install).
