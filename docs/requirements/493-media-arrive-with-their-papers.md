# 493 - Media Arrive With Their Papers

## User Story

A picture lies in a folder, and three weeks later nobody knows what it cost, who may use it and
whether it is the last version. A film was "sent", but the page still shows the old one. After
this change pictures, films and sound travel with a sheet that says price, rights and checksum of
each file, and a delivery counts only when the file was read again at the place where it is used.

As the operator, I want to know price and rights before I pay or publish, so that no bill and no
claim surprises me.

As an agent that makes or fetches media, I want one sheet for all kinds, so that I do not invent a
new list per project.

As the one who builds a page or a film with them, I want a proof that exactly the approved files
arrived, so that I can go on without asking.

As a person who can be seen or heard, I want nothing of me published without my consent.

## What Exists and What Is Missing

| Part | Where | State |
| --- | --- | --- |
| Price before each purchase, a cap, a ledger, job files | [407](407-galaxy-asset-plan.md), `docs/harbour-art/BUDGET.md` | there, by hand and for one project |
| Checksum and size per 3D model | `scripts/harbour/models.py` | there, for the hub |
| Licence and checksum per foreign file | `PIN.json` below `orchestrator/vendor/` | there, for programs |
| New pictures and fonts without a mark of their rights | `kvb-check-legal` | there; sound and film count only as unknown files |
| Pictures on a question card | [483](483-pictures-on-a-question-card.md) | there |
| Files with checksums in a package | [464](464-packages-of-cloud-agents.md) | there |
| Planning a studio for a podcast | pull request 114, closed without a merge | makes media, delivers none |
| One sheet for all kinds, consent, proof of arrival | nowhere | **this document** |

## Decisions (from the task, 2026-12-27)

The tool is one of seven picked with the signed answer `dd9a303fda38db6f`, as the task says.

1. **What travels along**: "pictures, films and sound with price, rights and checksums, and a proof
   that they arrived."
2. **Money, personal data and every public write need a signed click.**

## Decisions of the agent (not confirmed)

1. **One sheet per delivery**, `media.json`. Per file: name, kind, checksum, bytes, size in pixels
   or length in seconds, a text that says what it shows; **where from**: made (tool, model, job),
   bought, recorded or foreign (address); **price** with currency or credits, and 0 is written out;
   **rights**: licence, the credit it asks for or "none", allowed uses, end date or "none";
   **people**: none, or recognisable with the number of the consent.
2. **An empty field stops the delivery.** Nothing is filled in by a guess: a missing price or right
   is a fault, not a default.
3. **Nothing in the sheet names a person who is seen or heard.** Name and consent stay in the
   private folder of the operator, as the sheet may be public. The credit a licence asks for is no
   such name: it has to stand there.
4. **Price first, as in 407**: quote, cap, card, purchase, then the balance is read again. What
   costs more than the signed amount is not bought. A retake counts against the same cap. The
   balance stands in the private ledger, never in the sheet.
5. **Checked before it leaves**: kind by content and not by name; place and camera data removed as
   in 483 while marks of author and licence stay, and the checksum taken after that; the licence
   allows the use the delivery names; no right has ended.
6. **What a signature for publishing covers**: the checksum of each file, the sheet and the place.
   Another file, sheet or place needs a new card. Within the run the click started, a missing file
   is sent again as the same bytes to the same place, three times in all. After that run the
   signature is used up: a file somebody took down later never comes back without a new click.
7. **Arrived means read again.** A program fetches each file from where it is used (a commit, an
   address of a page, a share) and compares the checksum. It writes `receipt.json`: file, place,
   time, result. The answer "201" of a server is no proof.
8. **Three results**: arrived; arrived but changed, when a platform writes the file anew, with its
   new checksum, size and length; missing. Only the first is green without a look.
9. **Large files stay out of git.** The repository holds sheet and receipt, the files lie in a
   store that keeps them as long as a sheet names them. The store of 464 deletes a package 30 days
   after its merge, so it only carries them there.
10. **Where it lives**: reading a place again and comparing needs no agent, so it becomes a command
    of package-manager, as `AGENTS.md` asks. Price, sheet and cards are a skill of their own,
    `kvb-media-deliver`. The descriptions of the skills are at their limit (1500 of 1500 words), so
    it has to save its words elsewhere. Making media stays outside. Open question: a skill of its
    own, or a part of another one?

## Alone and With a Click

| Alone | Only with a signed click | Never |
| --- | --- | --- |
| ask for a price, write the sheet, compute checksums, remove hidden data, fetch and compare, write the receipt | buy, publish, hand over to somebody outside, use a face or a voice, give out a licence | buy above the cap, publish without rights or consent, name a person seen or heard in the sheet or put their consent there |

## Approach

```mermaid
flowchart TD
    subgraph A["💶 A · Before the money"]
        A1["🧾 Wanted media, use, cap"] --> A2{"💬 Price asked: costs money?"}
        A2 -- "yes" --> A3{"🔑 Card signed?"}
        A3 -- "no" --> A1
    end
    A2 -- "no" --> B1
    A3 -- "yes" --> B1
    subgraph B["🗂️ B · Papers"]
        B1["🎨 Made, bought or recorded"] --> B2["🧹 Hidden data out, then checksum"]
        B2 --> B3{"📋 Sheet full, rights fit, consent there?"}
        B3 -- "no: names the field" --> B1
    end
    B3 -- "yes" --> C1
    subgraph C["📦 C · Delivery"]
        C1{"🌍 Public, a person or outside?"}
        C1 -- "yes" --> C2["🔑 Card with pictures and rights"]
        C1 -- "no" --> C3["📤 Sent"]
        C2 --> C3
        C3 --> C4{"🔁 Read again at its place: same checksum?"}
        C4 -- "yes" --> C5["🧾 Receipt: arrived"]
        C4 -- "changed" --> C6["👀 A look, then a receipt"]
        C4 -- "missing: again, three times in all" --> C3
    end
```

## Acceptance Criteria

### Sheet

- [ ] A sheet with one missing or empty field is refused with file and field, for each field once.
- [ ] A film named `.png` is refused by its content.
- [ ] After the check a picture and a film hold no place and no camera, and their author and licence
      marks are unchanged.
- [ ] A sheet with a mail address, a telephone number or a word in the place of a consent number is
      refused; one without the credit its licence asks for too.

### Money, Public and Rights

- [ ] A purchase without a signature, above the signed cap or with a changed list buys nothing.
- [ ] A balance that fell by another amount than the sheet's sum is named, and the sheet holds no
      balance.
- [ ] Without a signature nothing is published, and neither is a file, a sheet or a place that
      changed after it.
- [ ] A file whose licence does not name the use, or has ended, does not leave.
- [ ] A file with a recognisable person and no consent number does not leave.

### Arrival

- [ ] A file changed by one byte on its way is "arrived but changed", one that is not there is
      "missing", and both end the check with 1.
- [ ] A server that answers 201 and keeps nothing leads to "missing".
- [ ] A file that stays missing is sent three times in all and then named; one that arrived and was
      taken down later is named by the next check and not sent.
- [ ] A second check of the same delivery needs no upload and gives the same receipt but its time.

### Tests

- Unit: each field with a counter-check; the three results; the cap with a retake.
- Integration: a delivery of a picture, a film and a sound to a local server that swallows one file
  and shortens another.
- E2E: the card with a picture, a film and a sound at 390 and 1280 pixels, by keyboard alone.
