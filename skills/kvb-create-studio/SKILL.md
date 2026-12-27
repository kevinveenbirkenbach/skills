---
name: kvb-create-studio
description: >
  Plan a podcast's 3D studio shots within a station time budget.
---

Cheap episodes come from pictures that are rendered once. The script decides
by content keys and measured times; the agent decides what a passage needs.
Read `direction.md` before you write cues and `manifest.md` for the files.

```bash
S="python3 ${CLAUDE_SKILL_DIR}/scripts/studio.py"
$S check --manifest episode.json
$S plan --manifest episode.json --rates rates.json --ledger ledger.jsonl --cache cache
$S keep --manifest episode.json --cache cache --segment <key> --file <file> --frames <n> [--seam <x>]
$S record --manifest episode.json --ledger ledger.jsonl --segment <key> --seconds <s> --result ok|failed|sample
```

## Steps

1. Finish the sound of every planned language, then write the manifest: there is
   one video track for all of them, and each section lasts as long as its
   longest version. Reuse shots of earlier episodes by copying their entries
   unchanged: equal content has an equal key.
2. Run `check`, then `plan`, and obey its exit code:

   | Code | Decision | Do |
   | --- | --- | --- |
   | 0 | render | order exactly the listed segments |
   | 1 | stop | order nothing; reuse more, shorten, or ask the operator |
   | 2 | refused | correct the named field |
   | 3 | flatten | use each shot in `swaps` in place of its key, order the rest |
   | 4 | unmeasured | order only the named samples, `record` them, note them in `rates.json`, plan again |

3. Give the worker `worker_stop_after` as its hard stop, and have it confirm
   that it enforces one. The script plans; it cannot end a job elsewhere.
4. After each attempt, a failed one too: `keep` a good file first, then
   `record` its wall-clock time with start, checks and encoding. Count the
   frames in the file with `ffprobe -count_frames`; never copy the ordered
   number. Then plan again before the next order.
5. Assemble locally: private overlays go over the clean pictures, each language
   gets its own audio track and caption file. Look at samples of every new shot
   before release; a checksum proves the bytes, not the picture.
6. Report station time, reused segments, local assembly time and what is left.

## Rules

- **Six hours** of station time are the most for a regular episode of 45
  minutes; a shorter one gets its share, a longer one no more. Retries,
  samples, checks and encoding count. The forecast adds 20 % reserve.
- **First baking is separate.** Only shots listed under `baking` count there,
  against their own `limit_hours`, and each segment only until it was finished
  once. Never rename a shot to bake it again, and never raise a limit without
  the operator's word.
- **No guesses.** A rate counts only when it was measured on the same station,
  with the same renderer, size and settings, over 48 frames or more of the
  hardest typical shot of its class. The slowest sample wins.
- **One job per machine**, and never the same key twice.
- **Tokens**: call a model for cues, choices and exceptions, not for frames,
  polling or progress. The scripts answer those.
- Paid pictures or voices, consent, rights and publication keep their own
  gates; a plan opens none of them.
