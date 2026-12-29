"""film.json: what one film consists of, checked before anything is rendered. Stdlib only."""
import json
from pathlib import Path

from catalog import Refusal, by_id, work

FRAME = 1080 / 1920
SHOT_KEYS = {"id", "bars", "pan", "fit", "cx", "zoom"}
PRINT_KEYS = {"id", "name", "crop", "lift"}


def fractions(value, count):
    return (isinstance(value, list) and len(value) == count
            and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in value))


def box_problem(box):
    if not fractions(box, 4):
        return "needs [x, y, width, height] as fractions of the photo"
    x, y, w, h = box
    if w <= 0 or h <= 0 or x + w > 1.001 or y + h > 1.001:
        return "goes outside the photo"
    return None


def cuts(film):
    """Start of every shot plus the end of the film. Every cut after the opening lies on the beat grid."""
    music = film["music"]
    bar = 4 * 60 / music["bpm"]
    out, t = [0.0], music["first"]
    for shot in film["shots"][:-1]:
        t += bar * shot.get("bars", 1)
        out.append(t)
    return out + [music["end"]]


def shot_problems(shot, photo):
    extra = set(shot) - SHOT_KEYS
    if extra:
        yield "unknown keys: " + ", ".join(sorted(extra))
    if "fit" in shot and set(shot) & {"pan", "cx", "zoom"}:
        yield "fit excludes pan, cx and zoom"
    if "pan" in shot and not fractions(shot["pan"], 2):
        yield "pan needs [from, to] as fractions of the width"
    if "cx" in shot and not fractions([shot["cx"]], 1):
        yield "cx needs a fraction of the width"
    if "zoom" in shot and not (isinstance(shot["zoom"], (int, float)) and 0.3 <= shot["zoom"] <= 1):
        yield "zoom needs 0.3-1, the part of the height that stays"
    bars = shot.get("bars", 1)
    if not isinstance(bars, (int, float)) or bars < 0.5 or bars * 4 % 1:
        yield "bars needs a multiple of 0.25, 0.5 at least"
    if "fit" in shot:
        wrong = box_problem(shot["fit"])
        if wrong:
            yield "fit " + wrong
        elif shot["fit"][2] * photo["width"] < shot["fit"][3] * photo["height"] * FRAME:
            yield "fit is taller than the frame: use zoom or cx instead"


def problems(film, photos):
    known = by_id(photos)
    found, shots, music = [], film.get("shots") or [], film.get("music") or {}
    if len(shots) < 2:
        found.append("shots: at least two are needed")
    missing = [k for k in ("file", "bpm", "first", "end") if k not in music]
    if missing:
        found.append("music: no " + ", ".join(missing) + " (`photo.py music grid` prints them)")
    seen = set()
    for shot in shots:
        name = "shot {}: ".format(shot.get("id"))
        if shot.get("id") not in known:
            found.append(name + "no such photo")
            continue
        if shot["id"] in seen:
            found.append(name + "used twice")
        seen.add(shot["id"])
        found += [name + p for p in shot_problems(shot, known[shot["id"]])]
    for item in film.get("prints") or []:
        name = "print {}: ".format(item.get("id"))
        if item.get("id") not in known:
            found.append(name + "no such photo")
        if set(item) - PRINT_KEYS:
            found.append(name + "unknown keys: " + ", ".join(sorted(set(item) - PRINT_KEYS)))
        if not item.get("name") or "/" in item["name"]:
            found.append(name + "needs a name without a slash")
        wrong = box_problem(item.get("crop", [0, 0, 1, 1]))
        if wrong:
            found.append(name + "crop " + wrong)
    output = film.get("output", "")
    if not output.endswith(".mp4") or "/" in output:
        found.append("output: needs a plain file name ending in .mp4")
    if not found:
        grid = cuts(film)
        last = grid[-1] - grid[-2]
        bar = 240 / music["bpm"]
        if last < 2:
            found.append("the shots are {:.1f} bars too long for the music".format((2 - last) / bar))
        elif last > 7:
            found.append("the music goes on for {:.1f} bars after the last cut: add shots or lower music.end".format(last / bar))
    return found


def load(folder, photos):
    path = work(folder) / "film.json"
    if not path.is_file():
        raise Refusal("no {}: write it first, format in SKILL.md".format(path))
    try:
        film = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise Refusal("film.json: {}".format(error))
    found = problems(film, photos)
    if found:
        raise Refusal("film.json:\n  " + "\n  ".join(found))
    return film


def music_file(folder, film):
    path = Path(film["music"]["file"]).expanduser()
    path = path if path.is_absolute() else work(folder) / path
    if not path.is_file():
        raise Refusal("no music file {}".format(path))
    return path
