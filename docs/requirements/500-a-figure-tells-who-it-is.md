# 500 - A Figure Tells Who It Is

## User Story

As the operator, I want to read model, effort, context, maker, rank and name of an agent from its clothes, so that I know who stands before me without opening anything.

## Decisions (operator-confirmed 2026-12-28; do not re-litigate)

1. **New figures**: the 3D figures of the avatar repository replace the paper pictures, for agents and for people. Answer `8bf8d12f6dd5fadd`.
2. **Hat, glasses and backpack** are taken out of the free look of a figure. Each shows one fact. Answer `1adb6625d7776132`.
3. **Three facts, three signs**: model, effort and context are shown apart from each other, because a strong model can run with little effort and a small one with a full context. Answer `2bea279f96d2af3f`.
4. **The colour of the hat is the birthday**: the day on which the agent or the person came into the world. One year runs once through all colours. Answer `2bea279f96d2af3f`.
5. **The colour of the backpack is the provider**, and a sign of the maker or the model stands on it. Answers `003df5ffaea0143a` and `2bea279f96d2af3f`.
6. **The badge is a small shield on the heart**, drawn by the badge generator, with a small name tag above it. Answer `003df5ffaea0143a`.
7. **Shape of the hat = strength of the model**: cap for small, craftsman's hat for medium, top hat for large. A model that nobody listed gets no hat. This replaces the headgear of 402, decision 3.
8. **Glasses = effort**: slim for low, round for medium and high, goggles for everything above. No glasses means unknown, never "low".
9. **Backpack = context**: its size is the size of the window, the paper in it is what is used.
10. **The colours follow the seasons**: blue on 21 December, green on 21 March, yellow in June, orange red in September, then over violet back to blue. Rejected: the plain colour wheel from 1 January, because nobody remembers which colour belongs to which month.
11. **Birthday of an agent**: the day of the first line of its session record.
12. **Birthday of a person**: day and month only, given by that person, never the year. Without it the hat is grey.
13. **People** wear the hat in their colour, shield and name tag. They have no model, no effort and no context, so their hat is the plain craftsman's hat, and they carry neither glasses of effort nor a backpack.
14. **Makers' signs are drawn by us**. The real logos are trademarks and stay out.
15. **Three places**: the badge generator draws everything flat (shield, name tag, maker's sign) as settings of one function. The avatar repository builds the figure, with hats, glasses and backpacks as parts of their own. The hub puts the parts on by the live state. Rejected: 3D in the badge generator, because it is public and one small file without dependencies, while the bought body of the figures must not become public; everything in the hub, because the avatar repository builds the figures already.

The points 7 to 15 were proposed by the agent and confirmed with answer `5c6d6f1bb330c074`.

## Decisions of the agent (not confirmed)

1. **A session that continues an older one** keeps the birthday.
2. **Nothing depends on colour alone**: shape, sign and the text of the plate say the same, for people who see colours differently.
3. **Above 95 percent of the context** sheets of paper fall out of the backpack.

## Approach

```mermaid
flowchart TD
    subgraph A["🛡️ A · Badge generator"]
        A1["🏷️ Name tag and maker's sign as settings"] --> A2{"🧪 Tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🧍 B · Avatar repository"]
        B1["🎩 Hats, glasses, backpacks as parts"] --> B2["🏃 Ten movements on the new body"]
        B2 --> B3{"🧪 Movements clean, figure light enough?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🏝️ C · Hub"]
        C1["📡 Model, effort, context, birthday per session"] --> C2["🎒 Parts put on live"]
        C2 --> C3{"🧪 Tests green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Does the operator read each figure right?"}
        CF -- "✏️ changes" --> C2
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK"]
```

## Acceptance Criteria

### Badge generator

- [ ] One call draws the shield, one the name tag and one the maker's sign, each as an SVG without outside files.
- [ ] A name of 24 signs fits into the tag, a longer one is cut with a mark.

### Figure

- [ ] Hats, glasses and backpacks are meshes of their own; the body file holds none of them.
- [ ] Shield and name tag are never covered by a strap of the backpack, seen from the front.
- [ ] Each of the ten movements runs on the new body without a joint bent backwards.
- [ ] A figure with all its parts stays below the triangles that 408 allows.
- [ ] No file of the bought body lies in a public repository.

### Hub

- [ ] A change of model, effort or context of a running session changes only the hat, only the glasses or only the backpack.
- [ ] A session without a known effort wears no glasses, one with an unknown model no hat.
- [ ] 21 December, 21 March, 21 June and 21 September give blue, green, yellow and orange red; 31 December and 1 January differ by less than two degrees of the colour circle.
- [ ] No year of birth of a person is stored or sent to the page.
- [ ] The plate says model, effort, context, provider and birthday in words.

### Tests

- Unit:
  - [ ] Colour for each day of the year, shape for each model and effort, size and filling for each context, unknown values.
- Integration:
  - [ ] Model, effort and context read from a session record; a continued session keeps its birthday.
- E2E:
  - [ ] A figure changes its glasses while the page is open, and the plate says the same.
