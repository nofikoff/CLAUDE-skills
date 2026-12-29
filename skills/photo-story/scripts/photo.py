#!/usr/bin/env python3
"""Entry point of /photo-story. Starts on any Python 3.9+, then re-runs itself under uv with the pinned libraries.

photo.py scan <folder>                      describe every photo of the folder and its subfolders
photo.py sheets <folder> [--all | --best]   contact sheets; without a flag: all up to 250 photos, best of series above
photo.py near <folder> <id>...              frames shot around a photo
photo.py faces <folder> <id>...             faces at 100% from the originals
photo.py music search <section>...          free tracks: jazz, mood/happy, tag/birthday
photo.py music get <folder> <number>...     download tracks and print their beat grid
photo.py music grid <file>...               beat grid of a track the author gave
photo.py preview <folder>                   first and last framing of every shot of film.json
photo.py render <folder>                    the film
photo.py prints <folder>                    the print files
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSIDE = "PHOTO_STORY_INSIDE"
ALL_UP_TO = 250


def tool(name, hint):
    if not shutil.which(name):
        raise SystemExit("{} not found: {}".format(name, hint))
    return name


def enter_uv(argv):
    """--no-config and --no-project: a uv.toml or pyproject.toml of the current directory changes nothing here."""
    tool("uv", "brew install uv")
    command = ["uv", "run", "--quiet", "--no-config", "--no-project", "--python", "3.13",
               "--with-requirements", str(HERE / "requirements.txt"), "python", str(HERE / "photo.py")] + argv
    os.execvpe("uv", command, dict(os.environ, **{INSIDE: "1", "PYTHONDONTWRITEBYTECODE": "1"}))


def scanner():
    """The compiled scan.swift, cached by the hash of its source."""
    source = HERE / "scan.swift"
    binary = Path.home() / "Library/Caches/photo-story" / ("scan-" + hashlib.sha256(source.read_bytes()).hexdigest()[:12])
    if not binary.is_file():
        tool("swiftc", "xcode-select --install")
        binary.parent.mkdir(parents=True, exist_ok=True)
        draft = binary.with_name("{}.{}".format(binary.name, os.getpid()))
        subprocess.run(["swiftc", "-O", "-swift-version", "5", str(source), "-o", str(draft)], check=True)
        draft.replace(binary)
    return binary


def scan(folder):
    import catalog
    work = catalog.work(folder)
    (work / "thumbs").mkdir(parents=True, exist_ok=True)
    done = subprocess.run([str(scanner()), str(folder), str(work / "thumbs"), str(work / "catalog.json")],
                          stderr=subprocess.PIPE, text=True)
    noise = [line for line in done.stderr.splitlines() if "FBBA: creating" not in line]  # Vision logs its own start
    if noise:
        print("\n".join(noise), file=sys.stderr)
    if done.returncode:
        raise catalog.Refusal("scan failed")
    broken = [p["name"] for p in json.loads((work / "catalog.json").read_text(encoding="utf-8")) if p.get("error")]
    copies = catalog.mark_copies(folder)
    photos = catalog.load(folder)
    if not photos:
        raise catalog.Refusal("no readable jpg, heic or png in this folder")
    clock = [time.strftime("%Y-%m-%d %H:%M", time.gmtime(photos[n]["time"])) for n in (0, -1)]
    print("{} photos, {} .. {}".format(len(photos), *clock))
    print("vertical {}, horizontal {}".format(sum(p["height"] > p["width"] for p in photos),
                                              sum(p["height"] <= p["width"] for p in photos)))
    print("series {}, best of them {}".format(len(catalog.series(photos)), len(catalog.best_of_series(photos))))
    places = Counter(str(Path(p["name"]).parent) for p in photos)
    if len(places) > 1:
        print("folders: " + ", ".join("{} {}".format("(top)" if k == "." else k, n) for k, n in places.items()))
    if copies:
        print("{} identical copies left out".format(copies))
    undated = sum(not p["dated"] for p in photos)
    if undated:
        print("{} without a shooting time: ordered by file date, check the order by eye".format(undated))
    if broken:
        print("unreadable, left out: " + ", ".join(broken))


def show(paths):
    for folder in dict.fromkeys(p.parent for p in paths):
        print("{}:\n  {}".format(folder, "  ".join(p.name for p in paths if p.parent == folder)))


def show_grids(files):
    import music
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as pool:
        for path, g in zip(files, pool.map(music.grid, files)):
            name = path.name if path.parent.name == "work" else str(path)  # film.json sits in the same work/
            print("{}  bars {}  regular {}  {}".format(path.name, g["bars"], g["regular"], g["shape"]))
            print('  "music": ' + json.dumps(dict(file=name, bpm=g["bpm"], first=g["first"], end=g["end"]),
                                             ensure_ascii=False))


def run(args):
    import catalog
    if args.command == "music":
        import music
        if args.action == "search":
            for t in music.search(args.rest):
                print("{id:>5}  {length:>5}  {title} — {author}  [{0}]".format(", ".join(t["tags"]), **t))
        elif args.action == "grid":
            show_grids([Path(f).expanduser().resolve() for f in args.rest])
        else:
            folder = Path(args.rest[0]).expanduser().resolve()
            if not folder.is_dir() or len(args.rest) < 2:
                raise catalog.Refusal("music get <folder> <number>...")
            catalog.work(folder).mkdir(parents=True, exist_ok=True)
            show_grids(music.download(args.rest[1:], catalog.work(folder)))
        return
    folder = Path(args.folder).expanduser().resolve()
    if not folder.is_dir():
        raise catalog.Refusal("no such folder: {}".format(folder))
    if args.command == "scan":
        return scan(folder)
    photos = catalog.load(folder)
    if args.command in ("sheets", "near", "faces", "prints"):
        import images
        if args.command == "sheets":
            everything = args.all or (not args.best and len(photos) <= ALL_UP_TO)
            chosen = photos if everything else [photos[i] for i in catalog.best_of_series(photos)]
            print("{} of {} photos".format(len(chosen), len(photos)))
            return show(images.sheets(folder, chosen))
        if args.command == "near":
            return show(images.neighbours(folder, photos, args.ids))
        if args.command == "faces":
            return show(images.faces(folder, photos, args.ids))
    import film as films
    film = films.load(folder, photos)
    if args.command == "prints":
        for path, (w, h) in images.prints(folder, photos, film.get("prints") or []):
            cm = " / ".join("{:.0f}x{:.0f} cm at {} dpi".format(w / d * 2.54, h / d * 2.54, d) for d in (300, 200))
            print("{}  {}x{}  {}".format(path, w, h, cm))
        return show([catalog.work(folder) / "prints.jpg"])
    import render
    grid = films.cuts(film)
    print("{} shots, {:.1f} s, the last one {:.1f} s".format(len(film["shots"]), grid[-1], grid[-1] - grid[-2]))
    if args.command == "preview":
        return show(render.preview(folder, film, photos))
    tool("ffprobe", "brew install ffmpeg")
    show([render.render(folder, film, photos), catalog.work(folder) / "check.jpg"])


def parser():
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = top.add_subparsers(dest="command", required=True)
    for name in ("scan", "sheets", "near", "faces", "preview", "render", "prints"):
        sub = commands.add_parser(name)
        sub.add_argument("folder")
        if name == "sheets":
            which = sub.add_mutually_exclusive_group()
            which.add_argument("--all", action="store_true")
            which.add_argument("--best", action="store_true")
        if name in ("near", "faces"):
            sub.add_argument("ids", nargs="+")
    sub = commands.add_parser("music")
    sub.add_argument("action", choices=("search", "get", "grid"))
    sub.add_argument("rest", nargs="+")
    return top


def main(argv):
    args = parser().parse_args(argv)
    if sys.platform != "darwin":
        raise SystemExit("photo-story needs macOS: faces and series come from Apple Vision")
    if args.command in ("music", "render"):
        tool("ffmpeg", "brew install ffmpeg")
    if not os.environ.get(INSIDE):
        enter_uv(argv)
    sys.path.insert(0, str(HERE))
    from catalog import Refusal
    try:
        run(args)
    except Refusal as refusal:
        raise SystemExit("photo-story: {}".format(refusal))


if __name__ == "__main__":
    main(sys.argv[1:])
