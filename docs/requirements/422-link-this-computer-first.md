# 422 - Link This Computer First

## User Story

Someone clicks their own picture to connect Matrix, OpenProject and GitHub,
and finds the word `null` and rows that say "Checking" forever. After this
change the page says what is missing and starts one guided step: a terminal
shows a short code, the code goes into the hub, and the set up of each
service opens by itself. So all services are connected in one go, and nobody
hands a password to the hub or to an agent.

As the operator, I want one step that links this computer and then walks me
through each service, so that agents can read them and I always know what to
do next.

## Decisions (order of message `715e3e97ec2e9b71` through the coordinator, 2026-12-22; do not re-litigate)

1. **A read that ends**: the popup reads the stored scan of the repositories
   and no longer joins every repository, task, review and run. Evidence: that
   join took 9.5 s on the live data while the page gives up after 8 s, so the
   rows never left "Checking". A part that is not read yet shows nothing
   instead of `null`. Eight other places of the hub had the same fault, such
   as the queue and the import of accounts; they are fixed too.
2. **One next step per service**: every service that is missing says the one
   thing to do about it. While this computer is not linked, or this browser
   did not link it itself, nothing can be set up, so all of them point to the
   link. The raw reason stays in the tooltip. Rejected: showing only that
   reason, which nobody can act on.
3. **One card for all services**: the button adds the card
   `connect-accounts`. It links the computer and then opens the set up of
   each service that is not connected. For the first set up this replaces
   decision 3 of [requirement 390](390-guided-account-setup-cards.md); its
   countdown and its card for an expired login stay there. Rejected: one card
   per service, since each would ask for the link first.
4. **The terminal shows, the page takes**: the code, tokens and passwords are
   typed into the page. It seals each secret to this computer, so the hub
   passes on a text it cannot open, and the host client stores the secret in
   the Secret Service. The terminal asks for no secret and shows none. The
   code is none either: it names this computer's offer for ten minutes, and
   the passkey still has to sign. Rejected: a token as part of a command,
   which a process list and a history would show.
5. **A stopped step goes on later**: `q`, Ctrl+C and a closed terminal input
   leave the card open, and the next run starts where the last one stopped. A
   hub that is away or restarts does not end the step: the terminal says so in
   one line and goes on once the hub is back. A code shown before that is void
   then, and Enter shows a new one. A refusal ends the step, with the hub's
   own words.
6. **Every browser links once**: a browser trusts only the key it linked
   itself, so a second browser links again. The old link stays until the
   passkey signed the new one. When this computer gets a stronger key on the
   way, the old link ends earlier, and the terminal says so.
7. **Room for the picture**: rings and badge reach out of the picture's box,
   so the head of a popup keeps that room for them. Evidence: at 1366 and at
   390 pixels they covered the heading "1. Link this computer".
8. **Not part of this**: EspoCRM as a further service with an API user that
   can only read, a read tool for agents with a list of allowed fields and an
   audit line for every read, and drafts for customers that go out only after
   a card. Each gets its own requirement and a review by Security 2.0.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🔎 Find what keeps the popup at Checking"] --> P2{"✅ Cause proven?"}
        P2 -- "🔁 no: measure again" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["👤 A · Popup"]
        A1["🖱️ Click your picture"] --> A2["📋 Every missing service says its next step"]
        A2 --> A3["🔗 Link this computer adds one card"]
    end
    A3 --> B1
    subgraph B["🧑‍💻 B · Guided step"]
        B1["⌨️ Terminal shows code and fingerprint"] --> B2["🔑 Code goes into the hub, passkey signs"]
        B2 --> B3["🚪 Set up of each missing service opens in turn"]
        B3 --> B4{"❓ Stopped halfway?"}
        B4 -- "⏸️ yes: the card stays, run it again" --> B1
    end
    B4 -- "🟢 no: each one connected or skipped" --> C1{"🧪 Tests green?"}
    C1 -- "🔴 no: fix" --> A1
    C1 -- "🟢 yes" --> D1["🏁 Review, commit card, install card, link once"]
```

## Acceptance Criteria

### Popup

- [x] The popup reads its connections without joining the repositories.
- [x] Before the first answer it shows no `null`. When a read fails, it shows
      the reason and Retry, and no row stays at "Checking".
- [x] While this computer is not linked, or this browser did not link it
      itself, every missing service says to link it first.
- [x] After that a service that was never set up, one that refuses its token
      and an OpenProject sign-in that ended each say their own next step; a
      connected service says none.
- [x] When this computer refuses a change, the page says so and does not blame
      the passkey that signed.
- [x] A browser that may not save anything here reads what to do first and the
      reason below it. No step shows `null`, and no other page does for a
      part that is missing.
- [x] A new read keeps the code field while it is in use, until another link
      makes the code old.
- [x] At 1366 and at 390 pixels rings and badge cover no text and no button,
      the frame around the code field is whole, and nothing scrolls sideways.

### Guided step

- [x] The button adds one card, whose command runs in the operator's own
      terminal and refuses to run inside an agent.
- [x] The terminal shows a code and the fingerprint of this computer and
      opens the popup with the cursor in the code field. The code, Enter and
      the passkey link the computer.
- [x] Then the set up of each missing service opens in turn. The step goes on
      by itself once the service is connected; Enter skips it.
- [x] A step stopped with `q` or Ctrl+C keeps its card open, and the next run
      goes on where it stopped.
- [x] Enter shows a new code and opens no second page. In two terminals only
      the newest code links, and both go on.
- [x] A hub that is away or restarts does not end the step, whether it happens
      at the start, before a code is made or between two services. The
      terminal says so once.
- [x] A hub that has just started or asks for a sign-in does not end the step
      either; a refused code does, with the hub's own words.
- [x] Linking again keeps the old link when it is broken off, and says so
      when the old link ends earlier.

### Safety

- [x] The command of the card and of the step holds no secret, and the
      terminal shows no line of the private keys.
- [x] A token typed into the page leaves it only sealed to the key this
      browser linked itself.

### Live

- [ ] After the install the operator links once, and the popup shows Matrix,
      OpenProject and GitHub as connected.

### Tests

- Unit:
  - [x] `tests/test_hub_account_link.py`: next steps, code field and every
        way the step can end; negative control: with one fix taken back at a
        time, the test of that fix fails.
  - [x] `tests/test_page_null_children.py`: no page script hands the browser a
        part that may be missing; negative control: each way to do so in a
        made-up script is found.
- Integration:
  - [x] `tests/test_hub_connect.py`: the card, its command and the exit codes
        that keep it open.
- E2E:
  - [x] `tests/e2e/test_account_popup_e2e.py`: the link from the terminal,
        code and Enter with a virtual passkey, both widths; negative control:
        without the room the rings cover the heading.
  - [x] `tests/e2e/test_host_pairing_seal_e2e.py`: what the hub receives is
        sealed; negative control: a swapped key gets nothing.
  - [x] `test_caller_bindings_e2e.py`, `test_accounts_import_e2e.py`,
        `test_queue_tab_e2e.py` and `test_queue_card_rows_e2e.py` in
        `tests/e2e/`: the lists that a helper builds show no `null`; negative
        control: without the fix each of them does.
