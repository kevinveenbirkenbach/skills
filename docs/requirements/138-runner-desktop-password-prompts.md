# 138 - Runner Password Prompts on the Desktop

## User Story

As the operator, I want hub operator rows that need a sudo password or a
gpg passphrase to ask me on my desktop, so that such rows run from the hub
instead of failing for lack of a terminal.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Desktop prompt**: the runner gives each row the desktop session's
   `DISPLAY`, `WAYLAND_DISPLAY`, `DBUS_SESSION_BUS_ADDRESS` and
   `XDG_RUNTIME_DIR`, `SUDO_ASKPASS` pointing at a graphical askpass, and
   `GPG_TTY` unset so gpg-agent uses its graphical pinentry. No password
   passes through the hub, a card, a log or a file. Rejected: a PTY prompt
   on the card (every keystroke crosses browser and hub); an unlock-once
   password file (a stored secret); keeping such rows manual.
2. **sudo -A**: a row that needs root uses `sudo -A`; for Ansible the
   runner maps `--ask-become-pass` to askpass-based become, so the prompt
   shows on the desktop. A row without a desktop session or without an
   askpass fails at once with `no desktop prompt available` instead of
   hanging.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔐 A · Desktop prompts"]
        A1["🖥️ Runner passes desktop env and askpass"] --> A2["🧩 --ask-become-pass mapped to askpass"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator check row on the desktop?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Prompts

- [ ] A hub row `sudo -A true` shows the desktop askpass dialog; the right
      password gives exit 0, Cancel a non-zero exit with
      `askpass cancelled` on the card.
- [ ] A hub row `gpg --decrypt <file>.gpg` shows the graphical pinentry.
- [ ] `operator/deploy-msi-dsk-dj` with `--ask-become-pass` runs from the
      hub card through the desktop prompt.
- [x] Without a desktop session the row ends within 5 s, naming the cause.

### Secrecy

- [ ] No password appears in the row log, the card or the runner journal
      (checked by a grep over all three after a run).

### Tests

- Unit:
  - [x] Environment assembly, the `--ask-become-pass` mapping, the
        missing-desktop refusal.
- Integration:
  - [x] A stub askpass returning a fixed secret and a `sudo -A`-like stub
        that checks it, run through the runner.
- E2E:
  - n/a: a desktop dialog needs a live session; covered by a manual check
    row for the operator.
