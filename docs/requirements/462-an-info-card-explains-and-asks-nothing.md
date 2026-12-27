# 462 - An Info Card Explains and Asks Nothing

## User Story

As the operator, I want agents to lay a blue card with an explanation or a drawing
into my deck, so that I understand something without having to approve anything.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **Blue** (operator chat): info cards are blue, in contrast to the red ones that
   run as root and the orange ones that wait for a signature.
2. **Nothing to approve**: they carry drawings and information, mainly
   explanations, and never ask for a decision.
3. **At the back of the same deck** (card 49a70187d7807feb, verified message
   39354e9043201489): first everything that waits for the operator, then the info
   cards. Rejected: a blue deck of its own (easily overlooked), sorted in by time
   (interrupts the approving).

## Decisions of the agent (not confirmed)

1. **One tool**: `info_card(title, text, images, replaces, agent)` on the hub's MCP
   server. The title has at most 90 characters, the text is Markdown with Mermaid
   (260) up to 20 KB, and up to four images, PNG, JPEG, WebP or SVG, hold 1 MB
   together.
2. **Nothing in it runs**: images are shown as images, so a script inside an SVG
   stays dead; no image or script is loaded from elsewhere; links open in a new tab
   (427).
3. **It cannot ask**: the tool takes no options, no command and no row. The reply
   of the operator to one is a question, never an approval, and says so to the
   agent.
4. **Three buttons**: Read, which needs no passkey and takes the card away; Ask
   back, which sends the operator's words to the agent as a signed message like
   every other; Keep, which leaves the card in the deck across reloads.
5. **No flood**: an agent has at most three unread ones, a fourth is refused and
   names them; `replaces` puts a new version in the place of an old one. Info
   cards make no sound and do not count as waiting; the deck shows their number on
   its own, in blue.
6. **Read ones stay findable** for 30 days in the Stream, with their agent.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🎨 Drafts, picked by card"] --> P2["📋 Requirement"]
    end
    P2 --> A1
    subgraph A["🤖 A · The tool"]
        A1["📝 info_card with text and images"] --> A2{"🛡️ Fits the limits, nothing runs?"}
        A2 -- "no" --> A3["↩️ Refused with the reason"]
        A2 -- "yes" --> A4["💾 Kept by the hub"]
    end
    A4 --> B1
    subgraph B["🔵 B · The card"]
        B1["🃏 Blue card at the back"] --> B2["👁️ Read · 💬 Ask back · 📌 Keep"]
        B2 --> B3{"🧪 Unit and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install card"]
```

## Acceptance Criteria

### The tool

- [ ] A title of 91 characters, a text above 20 KB, a fifth image, another file
      type and a fourth unread card are refused, each with its own reason.
- [ ] `replaces` puts the new version in the same place; the card of another agent
      cannot be replaced.
- [ ] The tool has no field for options or commands.

### The card

- [ ] An info card stands behind every card that waits for the operator, also when
      it is older, and is not part of the number that waits.
- [ ] Read takes it away without a passkey, in every open browser, and undo brings
      it back; Keep holds it across a reload.
- [ ] Ask back reaches the agent as a signed message that names the card, and
      `operator_message` returns it.
- [ ] An SVG with a script and a Markdown text with HTML run nothing.
- [ ] The blue keeps the text contrast of the design standard (306) in the light
      and the dark theme, and the card says "Info" beside the colour.

### Tests

- Unit: the limits with their negative controls; the order of the deck; the count;
  the SVG and HTML cases.
- Integration: from the MCP call over the store to the drawn card, and Ask back to
  the agent.
- E2E: a card with a Mermaid drawing and an image at 1920 and 390 with
  screenshots; read, undo, keep.
