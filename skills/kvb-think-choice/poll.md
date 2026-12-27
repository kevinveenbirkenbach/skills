# Matrix poll

For one simple choice in a direct message on Matrix: a native poll (MSC3381)
that the operator answers with one tap. A larger set goes into the private
form of `form.md`. A poll outside the direct message with the person you ask,
or one that others can read, needs the operator's explicit approval first.

## Check the room

Read these from the server, never from memory or a display name:

- The joined members are you and the person you ask, compared by full Matrix
  ID (`@name:server`).
- The state event `m.room.encryption`. When the room is encrypted, send the
  poll only through a client that encrypts it and can decrypt the votes.
  Without one, ask in text through your normal chat route. Never send a plain
  event into an encrypted room, never switch encryption off, and never move
  the question to an unencrypted room. When the state cannot be read, treat
  the room as encrypted.

## Send

Rooms of today take the unstable names. The event type is
`org.matrix.msc3381.poll.start`, the content:

```json
{
  "org.matrix.msc1767.text": "Which intro?\n1. Short (recommended)\n2. Long\nOr answer in your own words here in the chat.",
  "org.matrix.msc3381.poll.start": {
    "kind": "org.matrix.msc3381.poll.disclosed",
    "max_selections": 1,
    "question": {"org.matrix.msc1767.text": "Which intro? Or answer in your own words here in the chat."},
    "answers": [
      {"id": "1", "org.matrix.msc1767.text": "1. Short (recommended)"},
      {"id": "2", "org.matrix.msc1767.text": "2. Long"}
    ]
  }
}
```

- One question, one selection, two to four numbered options, the recommended
  one first. The invitation to answer in free text stands in the question,
  because a poll has no text field. The first text is what a client without
  polls shows.
- Send with `PUT /_matrix/client/v3/rooms/{roomId}/send/{eventType}/{txnId}`.
  Choose one transaction ID per poll and save it with the room and the content
  before the first try. A retry repeats all three from the same device, so
  that the server does not post the poll twice. A new poll gets a new ID.
- Save the returned event ID, read the event back and compare it.
- Never edit a poll that was sent, because a vote would change its meaning.
  End it and send a new one.

## Read the vote

Do not assume that a vote reaches you: a chat gateway may pass on text
messages only. Before work depends on the answer, or on a schedule, ask the
server yourself:

`GET /_matrix/client/v1/rooms/{roomId}/relations/{pollEventId}/m.reference`

Follow `next_batch` to the last page. In an encrypted room, decrypt before you
look at the types. A related event that you cannot decrypt makes the result
unknown, not empty. Then:

1. **End:** the first `org.matrix.msc3381.poll.end` by `origin_server_ts`
   closes the poll. It counts only from the sender of the poll or from
   somebody allowed to redact messages of others. Ignore later votes.
2. **Sender:** keep only events of the type
   `org.matrix.msc3381.poll.response` whose `sender`, as the server returns
   it, is the full Matrix ID you asked. Ignore everybody else, yourself
   included.
3. **Latest:** the vote with the newest `origin_server_ts` replaces all
   earlier ones. Its `answers` must be a list, of which only the first entry
   counts. An empty list, or an unknown ID, means no selection; do not fall
   back to an older vote.
4. **Redactions:** a redacted vote loses its relation and drops out, so the
   vote before it counts again. Read all votes anew each time instead of
   trusting a saved result. When the poll itself was redacted, it is
   withdrawn: take no answer from it.
5. **Free text:** read the chat after the poll too. The person's own words
   about this question go before a vote. When a vote came after the text and
   says something else, ask.

No vote means undecided: things stay as they are.

## Act

- A vote settles this one question, for preferences and work that can be
  undone. Publication, money, access, deletion, consent, a commit word and
  anything else that is sensitive need the operator's written word in the
  authenticated chat.
- Read once more right before you start. When the vote changes after that,
  stop at the next safe point and ask.
- When the question is settled, end the poll with
  `org.matrix.msc3381.poll.end`: an `m.relates_to` with `rel_type`
  `m.reference` and the poll's `event_id`, a short
  `org.matrix.msc1767.text`, and an empty object `org.matrix.msc3381.poll.end`.
  It gets a saved transaction ID of its own and follows the same encryption
  rule.
