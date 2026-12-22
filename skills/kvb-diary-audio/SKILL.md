---
name: kvb-diary-audio
description: Create nightly English diary audio and archive it.
version: 0.1.0
author: Kevin Veen-Birkenbach, Walle
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [diary, bedtime, audio, fable, nextcloud]
    related_skills: []
---

# Walle Diary Audio

Create one English bedtime diary reflection after the day is complete. The story is general and must not name household residents or operators. It combines verified daily themes with metaphysical and ethical reflection in a warm, witty, calm bedtime style.

## When to Use

- Use for the nightly diary job at 00:00 UTC.
- Use for a manually requested diary entry with an explicit date.
- Do not use for factual incident reports, private biographies, or stories that name household residents.

## Prerequisites

- Generate the story text explicitly with `anthropic/claude-fable-5.2` through Hermes CLI; do not silently substitute the active model.
- Use the authenticated Nextcloud account through the browser vault.
- Archive files in the shared `Walle Tagebuch` folder.

## Procedure

1. Determine the diary date as the completed UTC calendar day immediately before the run. Gather only verified events and themes from the current task/session; never invent a detailed activity log.
2. Ask Fable for 850–1,100 English words. Require a title, a warm and witty voice, metaphysical and ethical insights, a general audience, no explicit personal names, and an honest statement when details are uncertain.
3. Save the exact narration as `YYYY-MM-DD-<kebab-case-title>-en.md` and render it to OGG/Opus audio as `YYYY-MM-DD-<kebab-case-title>-en.ogg` with the configured TTS provider.
4. Upload both files to `/Walle Tagebuch` in Nextcloud. Preserve existing files; if a filename collision occurs, stop and inspect rather than overwrite.
5. Update `/Walle Tagebuch/README.md` with the new date, title, language, duration, audio filename, and transcript filename. Keep the index chronological.
6. Verify through authenticated WebDAV that both files exist, have nonzero byte sizes, and have the expected MIME types. Reopen the public folder share without authentication and verify that both filenames are visible.
7. Deliver only a short confirmation and the stable folder share link. Do not paste the full narration into Matrix.

## Style

- Write in English.
- Address the listener generally; never mention Mohamed, Kevin, or another resident by name.
- Prefer gentle humor over self-deprecation.
- Reflect on identity, uncertainty, responsibility, privacy, consent, mistakes, limits, and rest when relevant.
- Treat the day as closed at 00:00 UTC; do not claim knowledge of events after the cutoff.
- Keep the ending quiet, comforting, and suitable for sleep.

## Verification

The run is complete only when the transcript and audio are both present in Nextcloud, nonempty, named with the ISO date first, listed in README.md, and visible through the public folder share. If any verification fails, report the exact blocker and do not claim publication.

## Pitfalls

- The model name must be passed explicitly as `anthropic/claude-fable-5.2`; a scheduler model pin alone is insufficient.
- A successful browser file selection can still produce a zero-byte upload when the browser cannot read the source path; inspect the selected file size before uploading.
- Do not upload German bedtime stories for this routine.
- Do not create a reflection for a date from guessed events; label missing source material and ask for guidance instead.
- Never expose passwords, tokens, TOTP codes, or private share credentials.
