# Directing the studio

## The room

A warm workshop with a glass board, the same in every episode: fixed
landmarks, a few baked camera angles, clean boards without text. Begin with a
new episode; do not restyle one that is already cut or public.

## A board move

1. Tie the gesture to one spoken idea and point at the place on the board.
2. Ease into the detail, hold it until it can be read, two seconds at least.
3. Return to the pose where the move began, or cut to a reaction.

Mark such a shot with `"move": "board"`; `check` then refuses one without hold
or return. Captions stand still meanwhile. Vary the moves and leave pauses: a
camera that always drifts explains nothing.

## One picture, several languages

An episode has one video track and one audio track per language, so the picture
must be right for all of them:

- Show symbols, numbers, drawings and proper names, no sentences, in overlays
  too. What a screenshot says, the voice says as well.
- Captions are one file per language, never burned in.
- Finish the sound of every planned language first. A section lasts as long as
  its longest version; fill the rest with a loop or music.
- Tie gestures to the start of a section, not to a word, and use a talking
  motion that fits every language instead of exact lip sync.
- Keep voice, music and effects as separate stems: a new language then costs a
  mix and no picture.
- Test that the player offers several audio tracks before you promise them.

## Overlays

Highlights, symbols and screenshots lie over the picture and are added locally,
so a change costs no 3D frame. Give each overlay `"private": true` when it
shows anything not meant for the station. Cut private edges off before the
move, because every frame of a transition is visible.

## Interaction that is real

- **Choice**: ask for a prediction before the reveal, leave a moment to think,
  and give the answer a chapter of its own that viewers can jump to.
- **Question**: when a guest asks back, the host answers in the dialogue. An
  AI host says that it is one. Label what was added later, and never invent a
  reaction or an answer of a guest.
- **Link**: put it into the description after opening it, and note the day.
- Draw no button into the video that nobody can click.

## Cheap by design

- Bake wide view, board, listening and speaking loops once. Order close views
  only for the two or three moments that need depth.
- Give every expensive shot a `fallback`: a baked angle that a local 2D move
  can bring to life. Set `priority` by what the story loses without the shot.
- Keep cameras, lights and seeds in the manifest; one changed number is a new
  picture and costs a new render.
