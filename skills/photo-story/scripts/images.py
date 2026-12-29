"""Opening originals and drawing the pictures Claude looks at: contact sheets, neighbours of a frame, faces at 100%."""
import io
import subprocess
from concurrent.futures import ProcessPoolExecutor

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps

import catalog

FONT = "/System/Library/Fonts/Helvetica.ttc"
CELL_W, CELL_H, COLUMNS, ROWS = 380, 500, 5, 3
SRGB = ImageCms.createProfile("sRGB")
SRGB_BYTES = ImageCms.ImageCmsProfile(SRGB).tobytes()


def open_photo(folder, name):
    """The original upright and in sRGB. Pillow reads no HEIC, so sips converts it once into work/converted."""
    path = catalog.Path(folder) / name
    if path.suffix.lower() in (".heic", ".heif"):
        copy = catalog.work(folder) / "converted" / (name + ".jpg")
        if not copy.is_file():
            copy.parent.mkdir(parents=True, exist_ok=True)
            part = copy.with_suffix(".part.jpg")
            subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "best", str(path), "--out", str(part)],
                           check=True, capture_output=True)
            part.rename(copy)
        path = copy
    with Image.open(path) as image:
        profile = image.info.get("icc_profile")
        image = ImageOps.exif_transpose(image)
        if profile and image.mode == "RGB":
            source = ImageCms.ImageCmsProfile(io.BytesIO(profile))
            if "sRGB" not in ImageCms.getProfileDescription(source):
                return ImageCms.profileToProfile(image, source, SRGB, outputMode="RGB")
        return image.convert("RGB")


def draw_sheet(job):
    folder, target, cells = job
    rows = -(-len(cells) // COLUMNS)
    sheet = Image.new("RGB", (CELL_W * COLUMNS, CELL_H * rows), "#222")
    pen, font = ImageDraw.Draw(sheet), ImageFont.truetype(FONT, 24)
    for n, (name, label) in enumerate(cells):
        x, y = n % COLUMNS * CELL_W, n // COLUMNS * CELL_H
        with Image.open(catalog.work(folder) / "thumbs" / (name + ".jpg")) as thumb:
            thumb.thumbnail((CELL_W - 6, CELL_H - 34))
            sheet.paste(thumb, (x + (CELL_W - thumb.width) // 2, y + 30))
        pen.text((x + 6, y + 2), label, fill="yellow", font=font)
    sheet.save(target, quality=88)
    return target


def label(photo):
    return "{}  {:.2f}{}".format(photo["id"], photo["score"], "  blur" if photo["blurred"] else "")


def sheets(folder, photos):
    work, per = catalog.work(folder), COLUMNS * ROWS
    for old in work.glob("sheet_*.jpg"):
        old.unlink()
    cells = [(p["name"], label(p)) for p in photos]
    jobs = [(folder, work / "sheet_{:02d}.jpg".format(n // per), cells[n:n + per]) for n in range(0, len(cells), per)]
    with ProcessPoolExecutor(8) as pool:
        return list(pool.map(draw_sheet, jobs))


def neighbours(folder, photos, ids):
    """Frames shot around each id within three minutes: the score often misses the best smile of a series."""
    catalog.pick(photos, ids)
    order = {p["id"]: n for n, p in enumerate(photos)}
    jobs = []
    for i in ids:
        n = order[i]
        around = [p for p in photos[max(0, n - 12):n + 13] if abs(p["time"] - photos[n]["time"]) < 180]
        jobs.append((folder, catalog.work(folder) / "near_{}.jpg".format(i.replace("/", "-")), [(p["name"], label(p)) for p in around]))
    with ProcessPoolExecutor(8) as pool:
        return list(pool.map(draw_sheet, jobs))


def face_row(job):
    folder, name, faces, cell = job
    photo = open_photo(folder, name)
    row = Image.new("RGB", (cell * 4, cell), "#222")
    for n, (x, y, w, h, *_) in enumerate(sorted(faces, key=lambda f: -f[2] * f[3])[:4]):
        cx, cy, half = int((x + w / 2) * photo.width), int((y + h / 2) * photo.height), cell // 2 - 3
        row.paste(photo.crop((cx - half, cy - half, cx + half, cy + half)), (n * cell, 0))
    return row


def faces(folder, photos, ids):
    """Crops of the originals without scaling: focus on a face is not visible on a thumbnail."""
    chosen, cell, per, out = catalog.pick(photos, ids), 480, 4, []
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(face_row, [(folder, p["name"], p["faces"], cell) for p in chosen]))
    font = ImageFont.truetype(FONT, 26)
    for start in range(0, len(rows), per):
        part = rows[start:start + per]
        sheet = Image.new("RGB", (cell * 4, (cell + 32) * len(part)), "#222")
        pen = ImageDraw.Draw(sheet)
        for n, row in enumerate(part):
            sheet.paste(row, (0, n * (cell + 32) + 32))
            pen.text((4, n * (cell + 32)), chosen[start + n]["id"], fill="yellow", font=font)
        out.append(catalog.work(folder) / "faces_{}.jpg".format(start // per))
        sheet.save(out[-1], quality=90)
    return out


def print_file(job):
    folder, photo, item, number = job
    image = open_photo(folder, photo["name"])
    x, y, w, h = item.get("crop", [0, 0, 1, 1])
    image = image.crop((round(x * image.width), round(y * image.height),
                        round((x + w) * image.width), round((y + h) * image.height)))
    lift = item.get("lift", 0)
    if lift:  # raises shadows, black and white stay where they are
        curve = [round(255 * min(1, v / 255 + 2 * lift * v / 255 * (1 - v / 255) ** 2)) for v in range(256)]
        image = image.point(curve * 3)
    target = catalog.selection(folder) / "печать" / "{}_{}_{}.jpg".format(number, item["name"], photo["id"].replace("/", "-"))
    image.save(target, quality=97, subsampling=0, dpi=(300, 300), icc_profile=SRGB_BYTES)
    small = image.copy()
    small.thumbnail((620, 620))
    return target, image.size, small


def prints(folder, photos, items):
    (catalog.selection(folder) / "печать").mkdir(exist_ok=True)
    chosen = catalog.pick(photos, [i["id"] for i in items])
    with ProcessPoolExecutor(5) as pool:
        done = list(pool.map(print_file, [(folder, p, i, n) for n, (p, i) in enumerate(zip(chosen, items), 1)]))
    sheet, x = Image.new("RGB", (sum(d[2].width + 10 for d in done) + 5, 630), "#eee"), 5
    for _, _, small in done:
        sheet.paste(small, (x, 5))
        x += small.width + 10
    sheet.save(catalog.work(folder) / "prints.jpg", quality=92)
    return [(target, size) for target, size, _ in done]
