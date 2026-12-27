# 190 - Human Avatars

Source: operator request of 2026-12-03 ~11:20, relayed by Stage 2.0.

## User Story

As the operator, I want my picture next to "Orchestrator" and every human's
picture wherever a human appears, so that people are recognised at a glance.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Gravatar by e-mail** first; when Gravatar has no image, try other
   sources such as OpenProject.
2. **Every human**: the operator and the other people the operator
   orchestrates, everywhere a human appears.

3. **The hub fetches and caches** (operator pick 2026-12-04): the hub
   asks Gravatar for the sha256 of the e-mail (`d=404`), then OpenProject's
   avatar of the mapped user, caches the image on disk with its age and
   serves it from its own origin; the CSP stays without an external
   img-src and the browser never calls Gravatar. Rejected: allowing the
   Gravatar host in the CSP (every browser would send the hash out).
4. **E-mail from the people mapping of 192**: the first git author e-mail of
   the person, the operator's own from 191's popup. No e-mail hash for
   unmapped participants: an unmapped participant gets a picture only from a
   public handle (GitHub login, OpenProject user), else initials (operator
   pick 2026-12-09).
5. **Fallback**: initials on the person's colour circle. Rejected: the face
   glyph, an identicon.

Implementation note: the hub container asks no outside host, so the fetch
runs where the hub's other upstream reads run, in its host client
`client/avatars.py` on the avatars timer; the hub names the wanted pictures
and serves the cached files, the request thread only reads the disk.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + questions"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🖼️ A · Source chain and cache"]
        A1["🔗 Gravatar, OpenProject, GitHub into kept/people, TTL by mtime"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🙂 B · Pictures in the page"]
        B1["🧑 Header avatar, faces of every human, initials fallback"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Source chain

- [x] `GET /api/humans/wanted` (host clients only) names one entry for the
      operator and one per person with a source: the sha256 of the trimmed,
      lower case e-mail, the OpenProject user id and the GitHub login.
- [x] A person's e-mail is its first `git_email` identity of 192; the
      operator's is the Gravatar e-mail of 191's popup, kept only after a
      passkey signature.
- [x] `client/avatars.py` asks Gravatar (`d=404`) first, then the
      OpenProject avatar of the mapped user, then the GitHub picture, and
      stops at the first picture.
- [x] OpenProject is asked only while its host file names a url and the
      keyring holds a credential for it; the credential never follows a
      redirect.
- [x] A malformed entry of the hub's answer never reaches a file path or a
      host.

### Cache

- [x] A picture is written to `kept/people/<name>` atomically, its mtime
      its age; one younger than `REFRESH` is not fetched again.
- [x] A miss of every source leaves a marker, so the sources are asked
      again only after `REFRESH`.
- [x] A changed mapping gives the entry a new file name and the older
      picture of the same person goes.
- [x] `GET /api/humans/<id>/avatar` and `GET /api/humans/operator/avatar`
      answer from the disk only, without an upstream call.
- [x] The page CSP keeps `img-src blob:` with no external host.

### Page

- [x] The header shows the operator's picture next to "Orchestrator".
- [x] Every face of a human (the operator, a person, an unmapped
      participant) shows the cached picture.
- [x] Without a cached picture the face shows the initials on the human's
      colour circle.

### Tests

- Unit:
  - [x] the source chain order and the fallback: a Gravatar miss falls back
        to OpenProject, no source leaves a miss marker
        (`tests/test_hub_avatars.py`).
  - [x] negative control: a malformed entry is dropped.
  - [x] initials of names, logins and e-mails.
- Integration:
  - [x] the hub serves a cached avatar twice without an upstream call.
- E2E:
  - [x] Chromium: the header shows the operator's avatar, a person without
        a picture shows initials (`tests/e2e/test_human_avatars_e2e.py`).
