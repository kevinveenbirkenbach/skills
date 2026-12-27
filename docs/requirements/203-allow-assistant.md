# 203 - Allow Assistant

Refined by [237](237-allow-similar-describe-first.md): the assistant moves
into the dialog's sentence field and answers in plain words.

## User Story

As the operator, I want an assistant in the "Allow similar commands" dialog
that suggests a rule with a short reason and fills it in on my click, with
harness and model taken from what is installed and the cheapest one
preselected, so that I get a sound rule quickly without spending many tokens.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Where**: a folded "Assistant" panel beside the dialog of 202 (below it
   under 900 px). Opening it requests the first suggestion; nothing runs
   before.
2. **Harness and model**: the harnesses installed on the runner host
   (`claude`, `codex`, `gemini` on PATH) that `review.harnesses` (159) also
   lists; models from that list, which is kept cheapest first. The first
   installed harness with its first model is preselected. A harness with an
   empty model list shows disabled, naming the setting to fill.
3. **Runs**: one headless run per message, through the runner, with argv
   fixed per harness: Claude Code `claude -p --model <m>` with tools off,
   one turn, no session saved; Codex `codex exec -m <m>` in a read-only
   sandbox. The hub passes only harness name, model name and the prompt
   (on stdin); the runner refuses names outside the setting. 60 s cap.
   Needs a passkey session, no signature per message. Rejected: a radio call
   to a live agent (slow, interrupts its work); API keys in the hub
   (bypasses the harnesses).
   **Amended 2026-12-12 (operator pick 9db610d2104a4828)**: only harnesses
   that run with every tool off may assist; today that is Claude Code alone.
   The prompt carries agent-written ask text, so a prompt injection could
   make `codex exec --sandbox read-only` or `gemini -m` read any file of the
   operator account and return it as the reason. Codex and Gemini return
   once each has a proven no-tools mode. Rejected: signing each assist job
   (stops jobs nobody pressed, not an injection in a pressed one); accepting
   the finding as is.
4. **Lean context**: a fixed instruction of at most 300 tokens plus compact
   JSON: words with their allowed classes, current picks, tool, cwd, up to 8
   recent asks sharing the first two words (each cut to 160 characters), and
   how many rules already match; only the last 3 exchanges travel along.
   The reply is JSON `{picks, reason}`, the reason at most two sentences.
   Each reply shows its token count when the harness reports one.
5. **Rights**: suggest and Apply only. Apply sets the chips of 202 and
   recounts through `/api/rules/suggest`; picks outside a word's classes are
   refused with a message. The assistant never signs or creates a rule.
   Rejected: advice only; several rules at once (a later requirement).
6. **Masking**: every command passes the hub's credential mask before it
   enters a prompt.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes, after 202" --> A1
    subgraph A["🛰️ A · Runner"]
        A1["⚙️ Job kind assistant, fixed argv per harness"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🧠 B · Prompt"]
        B1["✂️ Lean context, masking, reply parsing"] --> B2{"🧪 Unit and integration green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["💬 C · Panel"]
        C1["🎛️ Harness and model selects, chat, Apply"] --> C2{"🧪 E2E with a fake harness green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Runner

- [x] Job kind `assistant` runs only the fixed argv of its harness; an
      unknown harness or model is refused before spawn.
- [x] Every harness the assistant runs has its tools off; `codex` and
      `gemini-cli` are refused with "runs only"
      (`test_every_harness_runs_with_its_tools_off_so_an_injected_prompt_reads_no_file`).
- [x] A run past 60 s is killed and reported as timed out.

### Prompt

- [x] The prompt holds at most 8 recent asks of at most 160 characters each
      and at most 3 earlier exchanges.
- [x] A token-shaped string in an ask reaches the prompt masked.

### Panel

- [x] The harness and model selects list only entries both installed and
      configured; the cheapest is selected on open.
- [x] Opening the panel shows one suggestion with its reason; Apply sets the
      chips and the sentence of 202.
- [x] No rule is created without Sign.

### Tests

- Unit:
  - [x] `tests/test_allow_assistant.py`: argv per harness, refusals, prompt
        caps, masking, reply parsing with invalid picks; negative controls.
- Integration:
  - [x] `tests/test_runner_assistant.py`: a fake `claude` on PATH answers
        JSON; the runner reports it back to the hub.
- E2E:
  - [x] `test_allow_assistant_e2e.py`: fake harness, the panel opens, Apply
        sets the chips, Sign is still required.
