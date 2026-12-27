# 427 - Web Addresses Open With One Click

## User Story

An agent asks the operator to open a page and writes its address on the card.
Today they mark the address with the mouse, copy it and paste it into a new
tab. After this change they click it, the page opens beside the hub, and the
card stays as it was.

As the operator, I want every web address in the hub to be a link into a new
tab, so that I reach what an agent names with one click.

## Decisions (operator-confirmed 2026-12-22; do not re-litigate)

1. **Everywhere**: cards, previews, messages, the console, logs and lists,
   not only the view the order showed.
2. **Always a new tab**: the hub stays open with everything typed into it.
3. **A link leads where it says**: a shortened or malformed address, one with
   a user name before the host and one whose host only looks like Latin
   letters stay text. Agents repeat foreign text, so a link must not hide its
   target.
4. **One helper for every view**: the element helper of the page links each
   text it gets, so a new view has links without doing anything. Rejected: a
   link rule per view, because the next view would miss it; a library, since
   the browser already reads addresses.
5. **The address ends where the sentence goes on**: a full stop, a closing
   bracket or a quote after it is no part of it.
6. **A line break is a line break**: a decision card shows the lines of its
   author. Other hidden characters stay visible as marks, so nobody hides an
   instruction in them.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Order of the operator"] --> P2{"✅ Requirement fits?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔗 A · Links"]
        A1["🔎 Find the addresses in a text"] --> A2{"🛡️ Leads where it says?"}
        A2 -- "🔴 no" --> A3["📝 Stays text"]
        A2 -- "🟢 yes" --> A4["🔗 Link into a new tab"]
        A3 --> A5{"🧪 Tests green?"}
        A4 --> A5
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> AF{"💬 Operator feedback on the pictures?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Address

- [x] An address in brackets, quotes, a list or a table opens without the
      character that follows it.
- [x] A bracket that belongs to the address stays part of it.
- [x] Every address of a text is a link; umlauts in its path arrive encoded.

### Safety

- [x] A shortened or malformed address, a placeholder, a user name before the
      host and a host in look-alike letters stay text.
- [x] Only `http` and `https` become links.
- [x] The opened page can neither reach the hub's window nor read which hub
      page it came from.

### Views

- [x] No view writes an agent's text past the helper.
- [x] A click on a link opens nothing around it: no card, no row, no option.
- [x] A decision card shows line breaks as lines.
- [ ] The operator opens an address of a card in a new tab.

### Tests

- Unit:
  - [x] `tests/test_hub_url_links.py`: ends of addresses, texts that stay
        text, the helper, clicks; negative control: a view that writes past
        the helper fails.
- Integration:
  - n/a: the server sends the same text as before.
- E2E:
  - [x] `tests/e2e/test_url_links_e2e.py`: a decision card with a preview in
        a real browser, on a phone and on wide screens.
