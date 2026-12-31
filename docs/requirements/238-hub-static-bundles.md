# 238 - Hub Static Bundles

Source: Quality requirement 025 (inline CSS and JavaScript in markup),
decision 7: Skills moves the CSS and JavaScript of
`orchestrator/templates/index.html.j2` into static files.

## User Story

As the operator, I want the hub page to load its CSS and JavaScript as two
static files instead of one inline block each, so that Quality's rule 025
passes without a waiver and the browser caches the code between visits.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Two bundles** (card fd3c6d10af545aa2): at start the hub concatenates
   the parts in today's include order into `app.css` and `app.js` and
   serves them as `/static/app.<sha>.css` and `/static/app.<sha>.js`; the
   page carries one `<link>` and one `<script src>`. The source files stay
   split as today. Rejected: one tag per file (about 199 requests, a long
   template); ES modules (rewrites the shared script scope of every file and
   every node-vm probe).
2. **Same content, same order**: `app.css` holds every part of today's
   style block plus the icon sheet the hub builds at start (`{{ icons }}`);
   `app.js` holds today's four script blocks in order, the last still
   wrapped in its strict IIFE.
3. **CSP unchanged**: both tags carry the page nonce, as
   `gibberlink.html.j2` already does for `/vendor/ggwave.js`; no `'self'`
   is added to `script-src` or `style-src`.
4. **Data islands stay inline**: `state`, `view` and `emoji-bases` remain
   `application/json` scripts (rule 025 decision 3).
5. **Cache by hash**: `<sha>` is the first 12 hex digits of the bundle's
   sha256; the route answers `Cache-Control: public, max-age=31536000,
   immutable` and `X-Content-Type-Options: nosniff`; any other name under
   `/static/` is 404.
6. **One builder**: the hub and the unit probes use the same function to
   build the bundles, so the node-vm probes read `app.js` instead of
   rendering the template.
7. **State through the API** (card 97ccd55de402fb1e, closes the 228
   residual): once SSO is enforced, the page embeds no state; `app.js`
   fetches `state` and `view` with the tab's session token (228), so the
   login cookie alone yields an empty shell. Without SSO the islands of
   decision 4 stay as today.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📦 A · Bundles"]
        A1["🧩 Builder, /static route, two tags in the template"] --> A2{"🧪 Unit and probes green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🌐 B · Page"]
        B1["🖥️ Hub page loads both bundles"] --> B2{"🧪 E2E green, rule 025 clean?"}
        B2 -- "🔴 no: fix" --> A1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Bundles

- [x] `index.html.j2` has no `<style>` element and no executable `<script>`
      without `src`; it holds one `<link rel="stylesheet" nonce>` and one
      `<script nonce src>` pointing at `/static/app.<sha>.css|js`.
- [x] `app.css` equals today's rendered style block plus the icon sheet,
      byte for byte apart from the surrounding tags.
- [x] `app.js` equals today's four rendered script blocks in order.

### Route

- [x] `GET /static/app.<sha>.js` answers 200, `text/javascript`, the
      immutable cache header and `nosniff`; a wrong sha or another name
      answers 404.
- [x] The page's CSP header is unchanged.
- [x] With SSO enforced, `GET /` with the session cookie but without the
      tab token holds no `state` or `view` data; the page loads both
      through the API with the token.

### Rule

- [x] `quality check` with rule 025 reports no `clean.inline-style`,
      `clean.inline-script` or `clean.inline-handler` finding in
      `orchestrator/templates/`, without a `nocheck`.
      Proof: `quality check --all` of quality 1.9.0 with the three rules on
      2026-12-30: no finding, and no `nocheck` stands in
      `orchestrator/templates/`; the same rules find an `onclick` put into
      `index.html.j2`.

### Tests

- Unit:
  - [x] `tests/test_hub_static_bundles.py`: order and content of both
        bundles, sha in the name, 404 for a wrong sha; negative control: a
        part missing from the order changes the bundle.
  - [x] Every node-vm probe that rendered `index.html.j2` reads `app.js`
        through the shared builder and stays green.
- Integration:
  - [x] a hub started in-process serves the page and both bundles; the
        page's tags name the served shas.
- E2E:
  - [x] Chromium: the hub page loads without a CSP violation in the
        console and the existing E2E specs stay green.
