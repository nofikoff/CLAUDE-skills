"""Vertical 1080x1920 film from film.json. Frames are split between processes, each writes its own part."""
import json
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import catalog
import film as films
from images import open_photo

cv2.setNumThreads(1)
WIDTH, HEIGHT, FPS = 1080, 1920, 30
FONT = "/System/Library/Fonts/Supplemental/Georgia Italic.ttf"
X264 = ["-c:v", "libx264", "-preset", "fast", "-crf", "19", "-threads", "2",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


class Film:
    def __init__(self, folder, film, photos):
        self.folder, self.film, self.shots = folder, film, film["shots"]
        self.photos = catalog.by_id(photos)
        self.cuts = films.cuts(film)
        self.end = self.cuts[-1]
        self.clip = lru_cache(maxsize=3)(self.load)

    def dissolve(self, k):
        return .2 if min(self.shots[k].get("bars", 1), self.shots[k - 1].get("bars", 1)) < 1 else .36

    def load(self, k):
        """Pre-scaled photo, first and last window (centre x, centre y, height), backdrop of a `fit` shot."""
        shot = self.shots[k]
        photo = self.photos[shot["id"]]
        a = cv2.cvtColor(np.asarray(open_photo(self.folder, photo["name"])), cv2.COLOR_RGB2BGR)
        h, w = a.shape[:2]
        if "fit" in shot:
            x, y, fw, fh = shot["fit"]
            tiny = cv2.resize(a, (max(8, w // 20), max(8, h // 20)), interpolation=cv2.INTER_AREA)
            s = max(WIDTH / tiny.shape[1], HEIGHT / tiny.shape[0]) * 1.01
            back = cv2.GaussianBlur(cv2.resize(tiny, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC), (0, 0), 38)
            top, left = (back.shape[0] - HEIGHT) // 2, (back.shape[1] - WIDTH) // 2
            back = (back[top:top + HEIGHT, left:left + WIDTH] * .5).astype(np.uint8)
            a = a[int(y * h):int((y + fh) * h), int(x * w):int((x + fw) * w)]
            return self.scale(a, WIDTH * 1.07 / a.shape[1]), None, None, back
        a = self.scale(a, max(HEIGHT * 1.12 / h, WIDTH * 1.12 / w))
        h, w = a.shape[:2]
        if "pan" in shot:
            start, stop = shot["pan"]
            return a, (start * w, h / 2, h * .97), (stop * w, h / 2, h * .97), None
        biggest = max((f[2] for f in photo["faces"]), default=0)
        fs = [f for f in photo["faces"] if f[2] > biggest * .5]
        fx = (min(f[0] for f in fs) + max(f[0] + f[2] for f in fs)) / 2 if fs else .5
        fy = sum(f[1] + f[3] / 2 for f in fs) / len(fs) if fs else .4
        fx, zoom = shot.get("cx", fx), shot.get("zoom", .9)
        wide = (fx * w, (fy + .14) * h if "zoom" in shot else h / 2, h * min(.995, zoom + .1))
        tight = (fx * w, (fy + .10) * h, h * zoom)
        return (a, wide, tight, None) if k % 2 == 0 or k == len(self.shots) - 1 else (a, tight, wide, None)

    @staticmethod
    def scale(a, s):
        return cv2.resize(a, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)

    def draw(self, k, t):
        a, first, last, back = self.clip(k)
        begin, finish = self.cuts[k] - .18, self.cuts[k + 1] + .18
        u = min(max((t - begin) / (finish - begin), 0), 1)
        h, w = a.shape[:2]
        if back is not None:
            tall = min(HEIGHT, round(WIDTH * h / w))
            z = WIDTH / w * (1 + .06 * u)
            m = np.float32([[z, 0, WIDTH / 2 - z * w / 2], [0, z, tall / 2 - z * h / 2]])
            out, y = back.copy(), (HEIGHT - tall) // 2
            out[y:y + tall] = cv2.warpAffine(a, m, (WIDTH, tall), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        else:
            cx, cy, ch = (p + (q - p) * u for p, q in zip(first, last))
            ch = min(ch, w * HEIGHT / WIDTH)
            cw = ch * WIDTH / HEIGHT
            cx, cy = min(max(cx, cw / 2), w - cw / 2), min(max(cy, ch / 2), h - ch / 2)
            z = HEIGHT / ch
            m = np.float32([[z, 0, WIDTH / 2 - z * cx], [0, z, HEIGHT / 2 - z * cy]])
            out = cv2.warpAffine(a, m, (WIDTH, HEIGHT), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return self.title(out) if k == 0 and self.film.get("title") else out

    @lru_cache(maxsize=1)
    def lettering(self):
        """Text mask and its shadow. The last line is the small one: a date or a place."""
        mask = Image.new("L", (WIDTH, HEIGHT))
        pen, y = ImageDraw.Draw(mask), 1600
        lines = self.film["title"]
        for n, text in reversed(list(enumerate(lines))):
            size = 62 if n == len(lines) - 1 and n else 124
            font = ImageFont.truetype(FONT, size)
            size = min(size, int(size * 940 / max(1, pen.textlength(text, font=font))))
            pen.text((WIDTH / 2, y), text, font=ImageFont.truetype(FONT, size), fill=255, anchor="ms")
            y -= 145 if size > 62 else 110
        shadow = np.asarray(mask.filter(ImageFilter.GaussianBlur(26)), np.float32)[..., None] / 255
        return np.asarray(mask, np.float32)[..., None] / 255, 1 - np.clip(shadow * 2.2, 0, .8)

    def title(self, frame):
        text, shade = self.lettering()
        return (frame * shade * (1 - text) + 250 * text).astype(np.uint8)

    def frame(self, n):
        t = n / FPS
        k = max(j for j in range(len(self.shots)) if self.cuts[j] <= t)
        out = self.draw(k, t)
        for j, other in ((k, k - 1), (k + 1, k + 1)):  # the neighbour across the nearest cut
            if 0 < j < len(self.shots) and abs(t - self.cuts[j]) < self.dissolve(j) / 2:
                share = (t - self.cuts[j]) / self.dissolve(j) + .5
                share = share if other > k else 1 - share
                out = cv2.addWeighted(out, 1 - share, self.draw(other, t), share, 0)
        light = min(1, t / .4, (self.end - t) / 1.4)
        return out if light >= 1 else (out * max(light, 0)).astype(np.uint8)


def part(job):
    folder, film, photos, number, start, stop = job
    target = catalog.work(folder) / "part{}.mp4".format(number)
    movie = Film(folder, film, photos)
    pipe = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "{}x{}".format(WIDTH, HEIGHT),
         "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"] + X264 + [str(target)],
        stdin=subprocess.PIPE)
    for n in range(start, stop):
        pipe.stdin.write(movie.frame(n).tobytes())
    pipe.stdin.close()
    if pipe.wait():
        raise catalog.Refusal("ffmpeg failed on part {}".format(number))
    return target


def strip(job):
    folder, film, photos, k = job
    movie = Film(folder, film, photos)
    a, b = movie.cuts[k], movie.cuts[k + 1]
    pair = [cv2.resize(movie.draw(k, t), (150, 267), interpolation=cv2.INTER_AREA) for t in (a + .1, b - .1)]
    out = cv2.copyMakeBorder(np.hstack(pair), 26, 4, 2, 4, cv2.BORDER_CONSTANT)
    cv2.putText(out, "{}: {}".format(k + 1, movie.shots[k]["id"].encode("ascii", "replace").decode()), (4, 19),
                cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 255, 255), 1, cv2.LINE_AA)
    return out


def used(film, photos):
    return catalog.pick(photos, [s["id"] for s in film["shots"]])


def preview(folder, film, photos):
    """First and last framing of every shot, 21 shots to a sheet."""
    work, photos, across = catalog.work(folder), used(film, photos), 7
    for old in work.glob("preview_*.jpg"):
        old.unlink()
    with ProcessPoolExecutor(8) as pool:
        cells = list(pool.map(strip, [(folder, film, photos, k) for k in range(len(photos))]))
    out = []
    for start in range(0, len(cells), 21):
        some = cells[start:start + 21]
        h, w = some[0].shape[:2]
        sheet = np.zeros((-(-len(some) // across) * h, across * w, 3), np.uint8)
        for n, cell in enumerate(some):
            sheet[n // across * h:(n // across + 1) * h, n % across * w:(n % across + 1) * w] = cell
        out.append(work / "preview_{}.jpg".format(start // 21))
        cv2.imencode(".jpg", sheet)[1].tofile(str(out[-1]))
    return out


def render(folder, film, photos):
    work, photos, target = catalog.work(folder), used(film, photos), catalog.selection(folder) / film["output"]
    music, end = films.music_file(folder, film), film["music"]["end"]
    total, count = int(end * FPS), min(8, os.cpu_count() or 4)
    edges = [total * n // count for n in range(count + 1)]
    with ProcessPoolExecutor(count) as pool:
        parts = list(pool.map(part, [(folder, film, photos, n, edges[n], edges[n + 1]) for n in range(count)]))
    (work / "parts.txt").write_text("".join("file '{}'\n".format(p.name) for p in parts))
    draft = work / "draft.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-i", str(work / "parts.txt"), "-i", str(music),
                    "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-t", str(end),
                    "-af", "loudnorm=I=-15:TP=-1.5,aresample=48000,afade=t=out:st={}:d=1.2".format(end - 1.2),
                    "-movflags", "+faststart", str(draft)], check=True)
    for p in parts:
        p.unlink()
    check(draft, films.cuts(film), total, work / "check.jpg")
    draft.replace(target)
    return target


def check(video, cuts, total, mosaic):
    """Decodes the whole file and lays out the middle frame of every shot as the viewer gets it."""
    facts = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=codec_type,width,height,nb_read_packets",
         "-of", "json", str(video)], check=True, capture_output=True).stdout)["streams"]
    pictures = [s for s in facts if s["codec_type"] == "video"]
    if len(facts) != 2 or not pictures or int(pictures[0]["nb_read_packets"]) != total:
        raise catalog.Refusal("the finished file is broken: {}".format(facts))
    middles = [int((a + b) / 2 * FPS) for a, b in zip(cuts, cuts[1:])]
    done = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-an", "-vf",
         "select='{}',scale=200:-2,tile=11x{}".format("+".join("eq(n,{})".format(m) for m in middles), -(-len(middles) // 11)),
         "-frames:v", "1", "-update", "1", str(mosaic)], capture_output=True, text=True)
    if done.returncode or done.stderr.strip():
        raise catalog.Refusal("the finished file does not decode cleanly: " + done.stderr[:300])
