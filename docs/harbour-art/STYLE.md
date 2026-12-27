# Harbour style guide

Operator pick 2026-12-09: style C of the preview round. Reference images in
previews/:

- Overview (Z0, bay): `hf_20261209_024406_ec15715e-b1df-4400-b169-211012af5d7d.png`
- Workshop (Z2): `hf_20261209_024408_8fd04879-baf5-4dce-be72-ff75d69ef48b.png`

Every asset prompt cites both job ids as style references. The rejected
previews and the comparison: STYLE-OPTIONS.md.

## Look

- **Material**: layered paper cut. Flat shapes with a slight paper grain,
  no outlines, edges defined by a darker or lighter neighbour shape.
- **Depth**: stacked layers with a soft drop shadow between them; three to
  five layers per asset. The scene uses the same layers for parallax.
- **View**: side-on from the water, like a cross-section. The quay runs
  left to right, buildings stand behind it, slipways and piers in front,
  water at the bottom. Rooms open to the viewer as cutaways.
- **Figures**: small, round, friendly. Robots have a round screen face seen
  from the front with two dot eyes and a smile, an antenna and ear caps;
  humans have a round head seen from the front. A figure is about one
  seventh of a workshop's height.
- **Light**: warm lamps are the only light inside the assets: lanterns,
  windows, hanging lamps, glowing tools. Lamps are a separate layer so the
  scene switches them by the time of day.
- **Never in an asset**: sky, sun, moon, stars, clouds (cosmos and the
  weather layer draw them), text, letters, numbers, logos.

## Palette

Measured from the overview reference (14-colour quantization):

| Role | Colour |
| --- | --- |
| Deepest shadow, hull pitch | `#282B2B` |
| Water, deep | `#233C48` |
| Water, lit | `#294958` |
| Stone and slate, dark | `#473D46` |
| Stone and slate, light | `#5D5060` |
| Dusk haze, distant hills | `#957083` |
| Wood, dark | `#553424` |
| Wood, mid | `#674733` |
| Wood, lit | `#9D5728` |
| Brick and warm wall | `#996661` |
| Ember, forge | `#CC6E44` |
| Lamp amber | `#D5944B` |
| Lamp glow, sail lit | `#E29A60` |
| Sail and paper | `#BB9F8C` |

Signal colours come from the hub and stay out of the assets: they are drawn
at run time (flags, signal ball, rings, belts).

## Day and night

The references show dusk. Assets are generated in this dusk palette with the
lamps on their own layer; the scene tints the asset layers from the cosmos
stage at run time (day lighter and cooler, night darker with lamps on), so
one asset set serves every hour.

## Zoom levels

| Level | Reference | Detail |
| --- | --- | --- |
| Z0 bay | overview | silhouettes, lamps as dots, ships by stage |
| Z1 pier | crop of the overview | figures recognisable, crates, cranes |
| Z2 workshop | workshop | tools, ticker strip, mailbox flag, telephone |
| Z3 workbench | crop of the workshop | workpiece boards, notebook pages, single tools |

## Processing

Measured on the 84 generated assets (2026-12-09):

- **Haze**: every transparent PNG carries a faint semi-transparent haze far
  around the object, up to the image border, so `magick -trim` crops
  nothing. The atlas builder crops by an alpha threshold of 10 %.
- **Edge-touching assets** (`water-far`, `water-near`, `hills`, `quay-wall`,
  `rail-track`): they run into the image border on purpose and tile
  horizontally. Their box comes from the same alpha threshold, never from
  the corner colour, which is what `%@` of ImageMagick uses.
- **Lamps**: the generator bakes lit lamps into every asset. The lamp layer
  of the Light rule is therefore derived (the warm bright pixels of the
  two lamp colours of the palette) or drawn at run time as glows over the
  lamp positions; the base layer is tinted without them.
- **Ship stages**: every stage after the hull cites the previous stage's
  job as an image reference; without it the generator draws another ship.
  The superseded takes and their reasons: [assets-jobs.json](assets-jobs.json).
- **Scale**: the PNGs come in different pixel sizes; the `world` size in
  [assets.json](assets.json) is the only scale the scene uses.
- **Second takes** (jobs 284 to 294): the strips `water-far`, `water-near`
  and `hills` were prompted with the suffix's last sentence replaced by
  "The strip touches the left and the right picture edge.", the water
  strips without "no water", and each with the palette list cut to its own
  colours. A strip that must repeat asks for identical scallops of equal
  width and the same height at both picture edges; a figure whose face is
  replaced at run time asks for a complete round disc with nothing over it;
  a small flat object asks for "seen exactly from the side, no top face
  visible".
