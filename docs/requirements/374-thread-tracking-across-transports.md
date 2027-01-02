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

Confirmed on 2 January 2027 (answer be2b506a904d0c8d to card
75201f65bbc26593):

- **16. Talks stay until the person is removed**: threads, answers, marks
    with their times and the records of mails and Matrix messages have no
    time limit. Removing the person deletes them (point 15), and the page of
    the person says so.

## Proposed, not confirmed yet

- **11. A time inside an answer is its sender's word** (1 January 2027): the
    marks read and replied
    hold the time the hub saw them, and a thread an answer opens is sorted
    by it; the time a mail or a Matrix message claims stands only beside
    the answer itself, so nobody outside puts a thread on top of the list.
- **12. The mail client reads answers of whom it wrote to** (1 January
    2027): `client/mail.py` keeps, out
    of the hub's reach, the addresses it sent a signed mail to, and opens
    mails from these alone; the hub's list of people can narrow that and
    never widen it. A mail nobody can read is left out and named in the
    client's log without its words or its sender; one that holds no plain
    text arrives as a sentence that sends the reader to the mailbox. An
    answer the hub does not take, by mail or Matrix, is left out and named in
    the log by its number or its event, and the ones behind it still arrive.
    The place in the inbox
    moves on once the hub took the answers before it. When the mail server
    numbers its inbox anew, the log says that the answers since the last run
    were not read.
- **13. A mail waits while the server is away** (1 January 2027): it stays
    queued until the server answers
    or its signature ends after 15 minutes. A mail or a Matrix message whose
    run was cut off while it was sent ends as failed, at the first run after
    five minutes, with the words that it may have gone out, and is never sent
    a second time by itself. A mail or a Matrix message is
    marked sent only once its server took it; one that may have gone out has
    no mark and says so.
- **14. A mail proves no sender** (2 January 2027): an answer carries the
    name of a person only when it refers to a mail the hub sent to exactly
    that address. The `<n>` of decision 6 is a random reference of each mail,
    which the hub stores. Any other answer stands as "a mail that says it is
    from" the address, and all of these in the name of one person share one
    thread. Whoever saw a mail of the hub can still answer it in that name.
    An answer a program wrote (`Auto-Submitted`, RFC 3834) is shown and sets
    no mark.
- **15. What the hub keeps of a person goes with the person** (2 January
    2027): a thread holds name, address, marks, the time of each, which
    includes when a Matrix message was read, and the first 300 characters of
    an answer, with "…" behind a longer one. The address and the text of a
    mail leave `mail.json` once it was sent, failed or refused; where the
    mail server names the address, "the recipient" stands. Removing the
    person deletes their rows, answers, mails and Matrix messages, and the
    next run of the mail client forgets the address. The Stream and the audit
    log only ever grow: an answer by mail stands there without name, address
    or words, one by Matrix with its name and first words (149).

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

- [x] A channel message bound to radio, Matrix and email stores one thread
      id, and the radio row, the Matrix event content and every outgoing
      `Message-ID` carry it.
      Evidence: tests/test_hub_threads.py,
      test_one_thread_id_goes_out_on_every_way_and_each_recipient_gets_sent_and_delivered.
- [x] Every recipient and transport has a row in `thread_marks` with
      `sent` set at hand-over to the transport.
      Evidence: the same test; a recipient without a mark yet has no row,
      which the page shows as "not yet". A message that was refused, or
      failed before its hand-over was reported, gets none: TestHowAMailEnds
      of tests/test_hub_channel_answers.py.
- [x] A later, earlier-stamped receipt does not move a mark back; no mark
      is ever cleared.
      Evidence: tests/test_hub_threads.py,
      test_the_first_time_of_a_mark_stays_whatever_comes_later.

### Receipts

- [x] A stubbed homeserver's send answer sets Matrix `delivered`; an
      `m.read` receipt of that recipient sets `read`; a receipt of another
      user sets nothing.
      Evidence: tests/test_hub_threads.py,
      test_a_read_receipt_marks_its_writer_at_or_after_the_message_and_nobody_else
      and test_a_receipt_of_an_older_message_leaves_the_newer_one_unread.
- [x] A stubbed SMTP server's 250 for a recipient sets email `delivered`;
      a 550 leaves it unset and shows the refusal on that recipient.
      Evidence: tests/test_hub_threads.py,
      test_a_mailbox_the_server_refuses_shows_its_answer_and_is_not_delivered.
- [x] Email `read` shows `unknown` for every recipient, also after a
      reply.
      Evidence: tests/e2e/test_thread_tracking_e2e.py, on a mail that was
      answered.
- [x] A radio read by a session per 005 sets radio `read` for that agent.
      Evidence: tests/test_hub_threads.py,
      test_an_agent_that_read_its_radio_gets_read_and_one_that_acknowledged_gets_replied.

### Replies

- [x] A Matrix reply with `m.relates_to` to the root lands in the thread
      and sets `replied` for its sender.
      Evidence: tests/test_hub_threads.py,
      test_an_answer_on_matrix_lands_in_the_thread_it_names_and_any_other_opens_its_own.
- [x] A mail with `In-Reply-To` of a sent `Message-ID` lands in the
      thread and sets `replied`; a mail without it, even with the thread's
      subject, starts a new thread.
      Evidence: tests/test_hub_threads.py,
      test_an_answer_by_mail_lands_in_its_thread_by_its_reference_and_never_by_its_subject,
      and for decision 12
      test_a_mail_of_somebody_this_computer_never_wrote_to_is_not_read_whatever_the_hub_lists
      and TestMailAnswers and TestMatrixAnswers of
      tests/test_hub_channel_answers.py; for decision 14
      test_a_mail_is_from_a_person_only_when_it_answers_one_the_hub_sent_there,
      test_an_answer_counts_only_with_the_reference_of_the_mail_it_answers and
      test_an_answer_a_program_wrote_is_shown_and_marks_nobody.

### Privacy

- [x] An outgoing mail holds no `<img>`, no remote URL besides links the
      operator wrote, and no per-recipient token in any link (check over
      the rendered MIME).
      Evidence: tests/test_hub_threads.py,
      test_each_mail_has_its_own_message_id_and_holds_the_signed_words_and_nothing_else
      and test_words_that_look_like_a_picture_stay_words.
- [x] No SMTP, IMAP or Matrix credential reaches the hub's state, page or
      logs.
      Evidence: tests/test_hub_circle_channels.py,
      test_the_password_of_the_mail_server_reaches_neither_the_hub_nor_a_page,
      and for the token of Matrix tests/test_hub_matrix.py,
      test_send_and_sync_through_the_host_client. For points 15 and 16
      TestWhatIsKept of tests/test_hub_channel_answers.py.

### Tests

- Unit:
  - [x] `tests/test_hub_threads.py`: id format, mark monotony, reply
        matching by relation and by `In-Reply-To`/`References`; negative
        controls: a subject match joins a thread and fails, a moved-back
        mark fails.
        Evidence: TestBook and TestThreads of that file.
  - [x] MIME build: one `Message-ID` per recipient, no pixel; negative
        control: an injected `<img>` fails.
        Evidence: TestMail of tests/test_hub_threads.py.
- Integration:
  - [x] Stubbed homeserver, SMTP and IMAP servers: one channel message,
        receipts and two replies end in one thread with the expected
        marks.
        Evidence: TestThreads of tests/test_hub_threads.py with
        tests/_mail_stub.py.
- E2E:
  - [x] `tests/e2e/test_thread_tracking_e2e.py` (`make e2e`): the thread
        view lists recipients by transport with their four marks, email
        read as `unknown`; screenshots at 1920 and 390.
        Evidence: the thread opens by mouse and by keyboard at 390 and 1920
        px.

## Open questions

- **Who tells outside people?** Nobody is told that the hub keeps when they
  read a Matrix message and what they answered. Whether they have to be told
  depends on what the hub is used for.
