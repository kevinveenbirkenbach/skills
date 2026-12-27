# 201 - Tasks 3D: Running Tasks Glow

## User Story

As the operator, I want every running task in the Tasks 3D view to pulse
with a soft glow around it, so that I see at once what is working.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Which**: a task whose register status is `running`; every other status
   stays a plain node.
2. **Look**: a soft halo in the node's own tone colour around the sphere,
   breathing in size and brightness, in the same frame loop as the agent
   badges.
3. **Reduced motion**: under `prefers-reduced-motion` the halo stays, still.

## Approach

```mermaid
flowchart TD
    subgraph A["✨ A · Glow"]
        A1["🏷️ running task node gets glow"] --> A2["🌟 halo sprite, pulse in the frame loop"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshot?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Glow

- [x] With one running, one done and one queued task, `#tasks/3d` shows
      `.graph3d[data-glows="1"]` (`test_tasks_3d_glow_e2e.py`).
- [x] The halo pulses unless `prefers-reduced-motion` is set.

### Tests

- Unit:
  - n/a: the glow flag is one comparison; the 3D page tests stay green.
- Integration:
  - n/a: no server change.
- E2E:
  - [x] `test_tasks_3d_glow_e2e.py`.
