---
name: photo-story
description: "Turn a folder of event photos into a vertical music video of the best shots and into print-ready files for the wall. `/photo-story <folder> [who goes on the wall, title, date, music]`. Use when the user runs /photo-story or asks to sort out photos of a party, birthday, trip or wedding: «разгреби фотографии», «отбери лучшие фото», «собери ролик / видео / слайд-шоу из фото», «фото на стену», «видео-коллаж под музыку». Works on photos that exist: it neither generates pictures nor retouches people. Marketing video with AI belongs to marketing-skills:video."
allowed-tools: Bash(python3 ~/.claude/skills/photo-story/scripts/photo.py:*), Read
---

# /photo-story

The scripts measure, draw and render; **the choice of photos is made by looking at them.** All commands: `python3 ~/.claude/skills/photo-story/scripts/photo.py --help`. Everything is written to `<folder>/_отбор/`; the originals are only read.

Talk to the author in Russian. Start without questions when the folder is known, and state the defaults taken: title «День рождения» or the event named, date from the photos, music chosen here, wall photos of the people the author named.

## Procedure

1. **`scan <folder>`** — reads the folder with its subfolders and leaves out identical copies. It orders photos by the camera clock, because file names lie: a counter rolls over from 9999 to 0001 in the middle of a party. Two cameras may disagree by hours, so check on the sheets that the story runs in order. The `folders:` line shows several events → one film per event: scan each subfolder on its own, or ask when the author wanted one film.
2. **`sheets <folder>`**, then Read every sheet. Up to 250 photos all are shown; above that, the best of each series. Say once that the reduced copies go to the model at this step, while `scan` runs on the Mac.
3. **Choose** by §Selection. For the closing shot and each wall photo run `near <folder> <id>...`: the score takes a sharp face over a real smile, and the best frame of a series is often one it dropped.
4. **`faces <folder> <id>...`** for every wall candidate: a missed focus on one face is invisible on a thumbnail. A slightly soft face limits the print size, and the report says so.
5. **Music** — §Music.
6. **Write `<folder>/_отбор/work/film.json`** — §film.json.
7. **`preview <folder>`**, Read the sheets. Each cell shows the first and the last framing of a shot. Fix every cut face, cropped guest and beheaded dog here: a full render takes about a minute, a preview seconds.
8. **`render <folder>`** in the background and **`prints <folder>`** beside it. Then Read `work/check.jpg` (the middle of every shot, taken from the finished file) and `work/prints.jpg`.
9. **Report** — §Report.

## Selection

- **The film is a story in time:** the place and the table → guests arrive → gifts → couples and groups → toasts and hugs → the hero or the family last. Shooting order is the base; a shot moves only when the story needs it.
- **35-45 shots for a minute and a half.** Every guest appears at least once; two shots of the same people in the same pose never.
- Emotion beats sharpness, sharpness beats composition. Closed eyes and a turned-away face drop a shot unless the moment is the point (a hug, a kiss, laughter).
- Details — glasses, food, balloons, a pet — are short pauses between people, half a bar each.
- **A hero of the film** (one child, one couple): photos of the same person in the same clothes and pose look like repeats, so 3-4 of them at most, each at another distance or in another action. The rest of the hero's time is video, when the folder has one. Close-ups of strangers go first.
- **Video in the folder** → find its scenes with ffmpeg `select='gt(scene,0.25)'`, lay out a frame of each with its second, then half-second steps around the moments chosen.
- **The wall takes 3-5 photos that read as a set:** different people or distances, one of them black and white at most. Only the people the author named, and nobody else in the frame when they asked for a couple.
- **People are matched to photos and descriptions the author gave**, by clothes and company across the shoot. A guest nobody named stays «гость»; no guesses about who is related to whom.
- **No retouching of faces and bodies.** The tools are crop and shadow lift. Before correcting a warm cast look at something white: a white shirt that is white means the warmth is the light of the place, and cooling it turns skin blue.

## Music

```bash
photo.py music search jazz mood/happy tag/birthday   # genre, mood/<x>, tag/<x>
photo.py music get <folder> <number>...              # several at once, prints the grid of each
photo.py music grid <file>                           # a track the author gave
```

- Pick by tags, length and `regular` (how even the beat is; above 0.6 cuts sit well). 85-100 seconds and a shape that does not fade halfway.
- **I cannot hear the track.** The report says so and asks the author to listen.
- [Mixkit Stock Music Free License](https://mixkit.co/license/) (read 2026-12-29): free for personal and commercial video, social media and YouTube included; not for TV, radio, CD, DVD or games, and the track is not passed on as a separate file.
- A commercial song the author supplies works for home viewing; a social network may mute or block it — one line about it.

## film.json

Coordinates are fractions of the upright photo, from the top-left corner.

```json
{
  "output": "День-рождения.mp4",
  "title": ["День рождения", "12 июня 2026"],
  "music": {"file": "mixkit-849.mp3", "bpm": 119, "first": 1.22, "end": 92.2},
  "shots": [
    {"id": "0234", "bars": 1.5},
    {"id": "9691", "bars": 0.5},
    {"id": "9631", "cx": 0.42},
    {"id": "0109", "zoom": 0.7},
    {"id": "0229", "pan": [0.3, 0.7], "bars": 2},
    {"id": "9716", "fit": [0.08, 0, 0.58, 1]},
    {"video": "party.mp4", "at": 58.75, "bars": 1.5, "cx": [0.86, 0.7, 0.54]}
  ],
  "prints": [{"id": "9789", "name": "объятие", "crop": [0.12, 0.02, 0.82, 0.82], "lift": 0.1}]
}
```

- `music` is the line `music get` or `music grid` prints. `title` is optional; its last line is the small one.
- `bars` — length in bars of four beats, 1 by default. The last shot lasts until `end`, and 3-6 seconds suit it.
- No framing keys: the window follows the faces with a slow zoom. `cx` moves it when a pet or a gift is cut off. `zoom` is the part of the height that stays: 0.65-0.8 for people shot full length from afar.
- **Horizontal photo:** the default window when its people stand close together; `pan` for a group in a row; `fit` when neither holds everybody — that part is shown whole over its own blurred copy. Trim empty sides in `fit`, or people come out small.
- **A moment of a video** instead of a photo: `video` is a path inside the folder, `at` its second. `cx` as a list follows a moving person, its values are spread evenly over the shot; `cy` and `zoom` below 1 cut closer. The sound is dropped, and the film takes the frame rate of the video. A shot reads 0.4 s more than its bars, and a cut of the source inside it is refused with its second.
- `prints.crop` keeps 2:3, 3:4 or 4:5, the sizes a photo lab prints. Cut at the waist or mid-thigh, never at a joint. `lift` 0-0.2 raises shadows.

The scripts check the file before rendering and name every mistake.

## Report

In this order: what is in the film and how long it is; the track with its author and the licence link, plus that it was not heard; the wall photos in a table with a print size each. Print size: `prints` gives it at 300 dpi and at 200 dpi, and 200 is still fine for a wall. Small originals → ask the photographer for full-size files and name them. Close with the paths.

If the author wants a social network: a vertical film is a Reel. With children or guests in it, mention once that a public account shows it to strangers.
