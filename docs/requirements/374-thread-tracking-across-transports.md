# 374 - Thread Tracking Across Transports

## User Story

As the operator, I want every message I send to a channel to keep one
thread across radio, Matrix and email, with sent, delivered, read and
replied per recipient and transport, so that I see who got it, who read it
and who answered, and every answer lands in the same thread, without
spying on outside people.

## Decisions (operator-confirmed 2026-12-15; do not re-litigate)

1. **One thread id per message**: a message carries one thread id across
   every transport its channel binds (373 decision 5).
2. **Four marks per recipient and transport**: sent; delivered (Matrix
   receipt, SMTP accepted); read (Matrix read receipt; for email
   `unknown`); replied.
3. **Replies join the thread**: a reply by email or Matrix lands in the
   same thread as the message it answers.
4. **No tracking pixels**: no read pixel, no remote image, no tracked link
   in any message. Rejected: a sent log only (replies lost); email read
   pixels (privacy-invasive for externals).
5. **Radio keeps its own receipts** (proposal, operator confirms with this
   card): for the radio transport, delivered is the post stored by
   `radio.py`, read and replied come from the seen marks and receipts of
   005 through the same read function; no second read rule.
6. **Thread id and its carriers** (proposal, operator confirms with this
   card): a random 128-bit id, `thr-` plus 26 base32 characters. Matrix:
   the message's event is the thread root and replies are matched by
   `m.relates_to` (`m.thread` or `m.in_reply_to`) to a root the hub sent.
   Email: one `Message-ID` per recipient, `<thr-…-<n>@<sending domain>>`;
   a reply is matched by `In-Reply-To` or `References`. Radio: the row
   carries the id. A Matrix message or mail matching no known root starts a
   new thread on its sender; the hub never guesses by subject or text.
   Rejected: a subject tag (outside clients rewrite subjects).
7. **Marks are first timestamps** (proposal, operator confirms with this
   card): each mark holds the time it was first seen and is never cleared
   or moved back; a reply sets replied and leaves an email's read at
   `unknown`. Matrix delivered is the homeserver's answer with the event
   id; Matrix read is an `m.read` receipt of that recipient at or after the
   event; email delivered is the SMTP server's 250 for that recipient.
8. **Inbound by host clients** (proposal, operator confirms with this
   card): `client/matrix.py` reads receipts and threaded replies in its
   sync (it reads direct-room replies today, `replies()`), and
   `client/mail.py` of 373 reads replies over IMAP on its timer, credential
   in the operator's keyring. The hub dials nothing.
9. **Store** (proposal, operator confirms with this card): tables `threads`
   and `thread_marks` (thread, recipient, transport, mark, time) in a
   `threads.db` beside `audit.db`, through `sqlitedb.Database` (192); the
   body text stays where the transport keeps it, the hub keeps ids, marks
   and the first 300 characters for the thread view.
10. **Files** (proposal, operator confirms with this card): a new
    `kvb_orchestrator/threads.py`; `handler.py`, `view.py`, `events.py`;
    `client/matrix.py`, `client/matrix_jobs.py`, `client/mail.py`;
    `skills/kvb-org-radio/scripts/radio.py` (id on the row);
    `templates/page-radiolog.js` and a new `templates/threadview.js`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
        P2 -- "🤖 yes" --> P3{"⭕ 373 channels on master?"}
        P3 -- "⏳ not yet" --> P4["⏸️ Wait for 373"]
        P4 --> P3
    end
    P3 -- "🟢 yes" --> A1
    subgraph A["🧵 A · Thread and marks"]
        A1["🆔 Thread id on radio, Matrix, email"]
        A2["📊 threads.db, first-timestamp marks"]
        A1 --> A2 --> A3{"🧪 Unit green, negative controls red?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📥 B · Receipts and replies"]
        B1["✅ Matrix receipts, SMTP 250, radio seen marks"]
        B2["↩️ Replies matched by relation or In-Reply-To"]
        B1 --> B2 --> B3{"🧪 Integration with stub servers green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🪟 C · Thread view"]
        C1["🧭 Marks per recipient and transport"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Thread and marks

- [ ] A channel message bound to radio, Matrix and email stores one thread
      id, and the radio row, the Matrix event content and every outgoing
      `Message-ID` carry it.
- [ ] Every recipient and transport has a row in `thread_marks` with
      `sent` set at hand-over to the transport.
- [ ] A later, earlier-stamped receipt does not move a mark back; no mark
      is ever cleared.

### Receipts

- [ ] A stubbed homeserver's send answer sets Matrix `delivered`; an
      `m.read` receipt of that recipient sets `read`; a receipt of another
      user sets nothing.
- [ ] A stubbed SMTP server's 250 for a recipient sets email `delivered`;
      a 550 leaves it unset and shows the refusal on that recipient.
- [ ] Email `read` shows `unknown` for every recipient, also after a
      reply.
- [ ] A radio read by a session per 005 sets radio `read` for that agent.

### Replies

- [ ] A Matrix reply with `m.relates_to` to the root lands in the thread
      and sets `replied` for its sender.
- [ ] A mail with `In-Reply-To` of a sent `Message-ID` lands in the
      thread and sets `replied`; a mail without it, even with the thread's
      subject, starts a new thread.

### Privacy

- [ ] An outgoing mail holds no `<img>`, no remote URL besides links the
      operator wrote, and no per-recipient token in any link (check over
      the rendered MIME).
- [ ] No SMTP, IMAP or Matrix credential reaches the hub's state, page or
      logs.

### Tests

- Unit:
  - [ ] `tests/test_hub_threads.py`: id format, mark monotony, reply
        matching by relation and by `In-Reply-To`/`References`; negative
        controls: a subject match joins a thread and fails, a moved-back
        mark fails.
  - [ ] MIME build: one `Message-ID` per recipient, no pixel; negative
        control: an injected `<img>` fails.
- Integration:
  - [ ] Stubbed homeserver, SMTP and IMAP servers: one channel message,
        receipts and two replies end in one thread with the expected
        marks.
- E2E:
  - [ ] `tests/e2e/test_thread_tracking_e2e.py` (`make e2e`): the thread
        view lists recipients by transport with their four marks, email
        read as `unknown`; screenshots at 1920 and 390.
