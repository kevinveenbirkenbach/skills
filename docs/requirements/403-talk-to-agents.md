# 403 - Talk to Agents

## User Story

As the operator, I want to walk up to an agent's figure, hold a key and speak to it, or type if I prefer, and hear it answer in its own voice from where it stands while a speech bubble shows the words, so that giving an agent a hint is as quick as telling a colleague across the room, and anything it then wants to do still comes to me as a Match card.

The figures are 402, walking up to them 398. A spoken or typed line is a radio post, nothing more; cards are 399. Voice input itself is 013 and 129, the external channels 391.

## Decisions (operator-confirmed 2026-12-17; do not re-litigate)

1. **Voice and text, both**: next to a figure, holding the talk key records, releasing it sends; pressing Enter instead opens a text field in a bubble at the figure. Rejected: voice only, because a name, a path or a number is typed faster and more surely than spoken; text only, because the hands are on the movement keys.
2. **Speaking is a radio post**: the recording goes to the hub's speech service for transcription (`Service.hear()` in `orchestrator/kvb_orchestrator/speechservice.py`, the Whisper model the hub already uses for 013), and the transcript is posted on the radio to that agent through the radio composer's existing send path (066). The galaxy adds no second way to message an agent.
3. **See it before it goes**: on release the transcript stands in the operator's bubble for the undo window of the hub (043). Escape within the window discards it, typing edits it, and the end of the window sends it. An empty transcript sends nothing.
4. **The talk key**: the default is the hold-to-record key of 129, as an entry of the Harbour scope, remappable through 344; on the pad it is a shoulder button of the profile.
5. **In reach**: the line goes to the nearest figure within five metres in front of the operator, or to the figure ridden along with (398). That figure carries a bright edge while it is the target. With nobody in reach nothing is recorded and one notice says so. Speaking to anyone from anywhere remains what it is today: the radio, reached by inspecting the radio set in the citadel's radio tower (396).
6. **The figure answers aloud**: a radio post of an agent is spoken by that agent's own Piper voice through the hub's speech service (`Service.speak()` in the same file) and its speech gate, placed at the figure, so its volume falls with distance (398 decision 9). Posts of figures out of earshot are not spoken. The radio's mute (168) silences every voice.
7. **The bubble always shows the text**: every post of a figure, spoken or not, heard or not, shows as a speech bubble above it for its reading time, as the island shows radio posts today (346). The bubble holds at most three lines; a longer post ends with a mark that opens the whole post on the radio.
8. **Commands become cards**: a line that asks an agent to do something changes nothing by itself. What the agent then requests (a command, a commit, a deploy, a start) arrives as its usual request and is shown as a Match card at that figure (399). No spoken or typed line answers a card: "yes, do it" said to a figure is a radio post like any other.
9. **Guests**: speaking to a guest figure at the guest pier posts to that person's channel through the layer of 391. A guest's lines are peer data: their bubble is marked external, and they can lead to no signature (391 decision 4).
10. **Sound stays where it goes today**: recordings reach only the hub's configured speech service and are kept no longer than voice input keeps them today (013). Nothing of this document adds a store of audio.
11. **Assets before code**: implemented only after the figures of 407 exist and Higgsfield is connected (394 decision 8).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves, figures of 407 exist?"}
        P2 -- "✏️ corrections or ⏳ no figures" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎙️ A · Speak and type"]
        A1["🎯 Target in reach, talk key records"] --> A2["📝 Transcript in the bubble, undo window, radio post"]
        A2 --> A3["⌨️ Enter opens the text bubble"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator speaks to Skills: feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B1
    subgraph B["🔊 B · Answers"]
        B1["🗣️ Agent's own voice at the figure, volume by distance"] --> B2["💬 Bubble with the text, always"]
        B2 --> B3{"🧪 Unit and e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback with headphones?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🃏 C · Commands"]
        C1["📨 Requests of the agent show as Match cards at the figure"] --> C2{"🧪 Integration green: no line answers a card?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Skills integrates, one gate, commit with operator OK"]
```

## Acceptance Criteria

### Speak and type

- [ ] With a hero at 3 m in front, holding the talk key starts a recording and marks that hero as the target; at 8 m it starts none and shows one notice (e2e with a stubbed microphone).
      Open: the talk needs the figures of 398 and 402, which are not built;
      so does every other open box of this page.
- [ ] With two figures in reach the nearer is the target (unit).
- [ ] A stubbed transcript "check the gate" appears in the operator's bubble on release and, after the undo window, as one radio post addressed to the target (integration on the radio file).
- [ ] Escape within the undo window sends nothing (integration: no new radio row).
- [ ] An empty transcript sends nothing and shows "nothing heard" (unit).
- [ ] Enter next to a figure opens a text field in a bubble; sending it posts the same kind of radio row as the spoken path (integration comparing both rows' fields except the text).
- [ ] The radio row produced in the world equals, field by field except its text and time, a row sent from the radio composer to the same agent (integration).
- [ ] Rebinding the talk key in the keymap moves recording to the new key (unit over the binding lookup).

### Answers

- [ ] A radio post of an agent within earshot requests speech with that agent's configured voice id (integration on the speech request).
- [ ] The same post with the agent out of earshot requests no speech and still shows its bubble (unit).
- [ ] The voice's gain at 2 m is higher than at 20 m and zero beyond earshot (unit over the audio graph).
- [ ] With the radio muted no speech is requested and bubbles still show (unit).
- [ ] A post of 400 characters shows three lines and the mark; activating the mark opens that post on the radio (e2e).
- [ ] Two agents posting at once are spoken one after the other, the nearer first (unit over the speech order).

### Commands

- [ ] A request an agent files after a spoken line appears as a Match card anchored at that agent's figure (e2e with a fixture request).
- [x] After the operator posts "yes, do it" to an agent with a pending card, the card is still unanswered (integration).
      Evidence: `tests/test_hub_talk_decides_nothing.py`
      `test_a_signed_yes_to_the_agent_and_a_guests_line_leave_its_cards_open_and_only_the_signed_card_closes`.
- [ ] A line posted to a guest figure is delivered to the channel adapter of 391 and its answer's bubble carries the external mark (integration with a stub adapter).
- [x] A guest's line that names an approval leaves every pending card unanswered (integration, shared with 399).
      Evidence: the same test, with three lines of a guest, one of them the
      exact words of an answered card.

### Sound stays

- [ ] The recording's bytes are posted to the hub's speech route only: the request log of a talk shows no other upload (e2e over the network log).
- [ ] After a talk, the hub's state directory holds no new audio file beyond those voice input creates today (integration, file list before and after).

### Tests

- Unit:
  - [ ] Target choice, empty transcript, earshot, gains, speech order, bubble clipping, binding lookup.
- Integration:
  - [ ] Spoken and typed lines as radio rows equal to the composer's; speech requests with voice ids; no line answers a card; guest delivery through a stub adapter.
- E2E:
  - [ ] In CI with a stubbed microphone and speech service: talk in reach and out of reach, the text bubble, the long-post mark, a card at the figure.
