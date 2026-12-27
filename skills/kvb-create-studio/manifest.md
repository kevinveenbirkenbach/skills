# The files of a plan

Paths in the manifest are relative to it. Times are seconds, frames count
from 1. A missing or unknown field is refused.

## `episode.json`

```json
{
  "episode": {"name": "episode-6", "minutes": 45},
  "station": "station-a",
  "render": {"renderer": "three-0.180", "width": 1920, "height": 1080, "fps": 24, "settings": {"samples": 4}},
  "baking": {"limit_hours": 8, "shots": ["wide"]},
  "shots": [
    {"id": "wide", "class": "room", "inputs": {"scene": "room.glb"}, "camera": {"pose": "wide"},
     "lighting": {"preset": "warm"}, "animation": {}, "seed": 7, "first": 1, "last": 96,
     "priority": 9, "loop_tolerance": 0.01},
    {"id": "board", "class": "close", "inputs": {"scene": "room.glb"},
     "camera": {"poses": [{"frame": 1, "pose": {"z": 5}}, {"frame": 48, "pose": {"z": 2}},
                          {"frame": 120, "pose": {"z": 2}}, {"frame": 168, "pose": {"z": 5}}]},
     "lighting": {"preset": "warm"}, "animation": {}, "seed": 7, "first": 1, "last": 168,
     "priority": 5, "fallback": "wide", "move": "board"}
  ],
  "cues": [
    {"start": 0, "end": 20, "shot": "wide", "overlays": []},
    {"start": 20, "end": 27, "shot": "board", "overlays": [{"file": "note.png", "private": true}]}
  ],
  "chapters": [{"title": "Start", "at": 0}, {"title": "The answer", "at": 300}],
  "interactions": [
    {"kind": "choice", "at": 240, "question": "Which one would you pick?", "chapter": "The answer"},
    {"kind": "question", "at": 600, "from": "guest", "question": "And you?", "answer_at": 606},
    {"kind": "link", "at": 900, "url": "https://example.org/", "verified": "2026-01-31"}
  ]
}
```

- The key of a segment covers the bytes of all `inputs`, `render`, `camera`,
  `lighting`, `animation`, `seed` and its frame range. Name every file that
  changes the picture, textures and page code too, or an old picture is
  reused. Id, class, priority and cues are not part of it.
- Shots are cut every 60 seconds, so a change after minute one keeps minute
  one, as long as the parameters stay equal.
- `class` groups shots that cost about the same per frame.
- `loop_tolerance` marks a loop. `keep` then asks for `--seam`, the measured
  difference between its last and first picture, in the unit you chose.

## `rates.json`

```json
{"samples": [{"class": "room", "station": "station-a",
  "render": {"renderer": "three-0.180", "width": 1920, "height": 1080, "fps": 24, "settings": {"samples": 4}},
  "frames": 48, "segments": 1, "render_seconds": 60, "failed_seconds": 0, "overhead_seconds": 25}]}
```

`overhead_seconds` holds start, loading, checks and encoding, and is charged
once per segment. `failed_seconds` holds broken tries of the sample. Write
down only what a clock showed.

## `ledger.jsonl`

`record` writes one line per attempt. Keep one ledger for the whole studio, so
that baking is remembered across episodes. Create it empty before the first
order, and never delete lines: they are the spent time.
