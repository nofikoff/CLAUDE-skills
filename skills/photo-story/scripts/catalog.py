"""Photos of a folder and its subfolders as scan.swift described them: short ids, scores, series. Stdlib only."""
import bisect
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

SELECTION = "_отбор"
CLOSED_EYES = 0.17


class Refusal(Exception):
    """A problem the caller can fix; printed without a traceback."""


def selection(folder):
    return Path(folder) / SELECTION


def work(folder):
    return selection(folder) / "work"


def short_ids(names):
    """The last number of the file name where it is unique, else the stem, else subfolder and number, else the whole path."""
    def number(name):
        found = re.findall(r"\d+", Path(name).stem)
        return found[-1] if found else Path(name).stem

    def placed(name):
        return "-".join(Path(name).parts[:-1] + (number(name),))

    ids = {}
    for rule in (number, lambda name: Path(name).stem, placed, lambda name: name):
        left = [n for n in names if n not in ids]
        seen = Counter(rule(n) for n in left)
        taken = set(ids.values())
        ids.update({n: rule(n) for n in left if seen[rule(n)] == 1 and rule(n) not in taken})
    return ids


def main_faces(faces):
    """Faces that are the subject: background guests are smaller than a third of the biggest one."""
    biggest = max((f[2] * f[3] for f in faces), default=0)
    return [f for f in faces if f[2] * f[3] >= biggest * 0.3]


def rate(photos):
    """Adds `score` and `blurred`. Sharpness is a rank inside this folder: its raw value depends on lens and light."""
    levels = sorted(f[6] for p in photos for f in main_faces(p["faces"]))

    def rank(value):
        return bisect.bisect_left(levels, value) / len(levels)

    for p in photos:
        faces = main_faces(p["faces"])
        p["score"], p["blurred"] = p["aesthetic"], False
        if faces:
            p["score"] += sum(f[4] for f in faces) / len(faces) + 0.4 * min(rank(f[6]) for f in faces)
            p["score"] -= 0.4 * sum(0 <= f[5] < CLOSED_EYES for f in faces) / len(faces)
            p["blurred"] = max(rank(f[6]) for f in faces) < 0.05
    return photos


def series(photos, same=0.33, gap=45):
    """Runs of near-identical frames shot without a pause: lists of indices in shooting order."""
    runs = []
    for i, p in enumerate(photos):
        near = p["distances"][:min(4, len(runs[-1]))] if runs else []
        if near and p["time"] - photos[i - 1]["time"] < gap and min(near) < same:
            runs[-1].append(i)
        else:
            runs.append([i])
    return runs


def best_of_series(photos):
    keep = []
    for run in series(photos):
        sharp = sorted((i for i in run if not photos[i]["blurred"]), key=lambda i: -photos[i]["score"])
        keep += sharp[:1 if len(run) < 6 else 2 if len(run) < 15 else 3]
    return sorted(keep)


def mark_copies(folder):
    """The same file kept in two folders is one photo. Returns how many copies were left out."""
    path = work(folder) / "catalog.json"
    photos, groups, copies = json.loads(path.read_text(encoding="utf-8")), {}, 0
    for p in photos:
        if not p.get("error"):
            size = (Path(folder) / p["name"]).stat().st_size
            groups.setdefault((size, p["width"], p["height"]), []).append(p)
    for group in groups.values():
        first = {}
        for p in group if len(group) > 1 else ():
            digest = hashlib.sha256((Path(folder) / p["name"]).read_bytes()).digest()
            if digest in first:
                p["copy_of"], copies = first[digest], copies + 1
            else:
                first[digest] = p["name"]
    path.write_text(json.dumps(photos, ensure_ascii=False), encoding="utf-8")
    return copies


def load(folder):
    path = work(folder) / "catalog.json"
    if not path.is_file():
        raise Refusal("no catalog for this folder: run `photo.py scan` first")
    photos = [p for p in json.loads(path.read_text(encoding="utf-8")) if not p.get("error") and not p.get("copy_of")]
    ids = short_ids([p["name"] for p in photos])
    for p in photos:
        p["id"] = ids[p["name"]]
    return rate(photos)


def by_id(photos):
    return {p["id"]: p for p in photos}


def pick(photos, ids):
    known = by_id(photos)
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise Refusal("no such photo: " + ", ".join(unknown))
    return [known[i] for i in ids]
