"""The whole way from a folder to a film and a print, on drawn pictures and a synthetic beat. macOS with uv, ffmpeg, swiftc.

The pictures are written by ffmpeg, so they carry no EXIF: the order comes from the file dates set here.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PHOTO = Path(__file__).resolve().parents[1] / "scripts/photo.py"
READY = sys.platform == "darwin" and all(shutil.which(t) for t in ("uv", "ffmpeg", "ffprobe", "swiftc", "sips"))
BPM, LENGTH = 120, 10


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-v", "error"] + [str(a) for a in args], check=True)


def digests(folder):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file() and "_отбор" not in p.parts}


@unittest.skipUnless(READY, "needs macOS with uv, ffmpeg and swiftc")
class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.folder = Path(cls.temp.name).resolve() / "мои фото"
        cls.folder.mkdir()
        # The counter rolls over: 9999 was shot before 0001.
        for n, (name, size) in enumerate((("IMG_9998.jpg", "800x1200"), ("IMG_9999.jpg", "1200x800"), ("IMG_0001.jpg", "800x1200"))):
            ffmpeg("-f", "lavfi", "-i", "testsrc2=s={}:r=1".format(size), "-vf", "hue=h={}".format(n * 90), "-frames:v", 1, cls.folder / name)
            os.utime(cls.folder / name, (1700000000 + n * 600,) * 2)
        subprocess.run(["sips", "-s", "format", "heic", str(cls.folder / "IMG_9999.jpg"), "--out", str(cls.folder / "IMG_9999.heic")],
                       check=True, capture_output=True)
        (cls.folder / "IMG_9999.jpg").unlink()
        os.utime(cls.folder / "IMG_9999.heic", (1700000600,) * 2)
        # A second camera with the same counter, a copy of a photo, and an earlier selection that must stay unread.
        for place in ("камера 2", "копии", "камера 2/_отбор"):
            (cls.folder / place).mkdir()
        ffmpeg("-f", "lavfi", "-i", "smptebars=s=800x1200:r=1", "-frames:v", 1, cls.folder / "камера 2/IMG_0001.jpg")
        os.utime(cls.folder / "камера 2/IMG_0001.jpg", (1700001800,) * 2)
        shutil.copy2(str(cls.folder / "IMG_9998.jpg"), str(cls.folder / "копии/photo.jpg"))
        shutil.copy2(str(cls.folder / "IMG_9998.jpg"), str(cls.folder / "камера 2/_отбор/IMG_5555.jpg"))
        (cls.folder / "broken.jpg").write_bytes(b"not a picture")
        cls.before = digests(cls.folder)
        cls.scan = cls.call("scan", cls.folder)
        cls.work = cls.folder / "_отбор/work"
        cls.beat = cls.work / "beat.wav"
        ffmpeg("-f", "lavfi", "-i", "aevalsrc='0.8*sin(2*PI*70*t)*exp(-18*mod(t-0.25+0.5,0.5))*gte(t,0.25)':s=44100:d={}".format(LENGTH), cls.beat)

    @staticmethod
    def call(*args):
        return subprocess.run([sys.executable, str(PHOTO)] + [str(a) for a in args], capture_output=True, text=True)

    def ok(self, *args):
        done = self.call(*args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def write(self, **changes):
        film = dict({"output": "film.mp4", "title": ["Проверка", "дата"],
                     "music": {"file": "beat.wav", "bpm": BPM, "first": .25, "end": 8.25},
                     "shots": [{"id": "9998"}, {"id": "9999", "fit": [0, 0, 1, 1]}, {"id": "0001", "zoom": .7}],
                     "prints": [{"id": "камера 2-0001", "name": "вторая"}, {"id": "9999", "name": "тест", "crop": [0, 0, .5, .5]}]}, **changes)
        (self.work / "film.json").write_text(json.dumps(film), encoding="utf-8")

    def test_scan_orders_by_time_and_names_what_it_left_out(self):
        self.assertEqual(self.scan.returncode, 0, self.scan.stderr)
        self.assertIn("4 photos", self.scan.stdout)
        self.assertIn("folders: (top) 3, камера 2 1", self.scan.stdout)
        self.assertIn("1 identical copies left out", self.scan.stdout)
        self.assertIn("4 without a shooting time", self.scan.stdout)
        self.assertIn("unreadable, left out: broken.jpg", self.scan.stdout)
        order = [p["name"] for p in json.loads((self.work / "catalog.json").read_text()) if not p.get("error") and not p.get("copy_of")]
        self.assertEqual(order, ["IMG_9998.jpg", "IMG_9999.heic", "IMG_0001.jpg", "камера 2/IMG_0001.jpg"])

    def test_grid_of_a_known_beat(self):
        out = self.ok("music", "grid", self.beat)
        self.assertAlmostEqual(float(re.search(r'"bpm": ([\d.]+)', out).group(1)), BPM, delta=.3)
        off = (float(re.search(r'"first": ([\d.]+)', out).group(1)) - .25) % .5
        self.assertLess(min(off, .5 - off), .04)

    def test_pictures_film_and_print(self):
        self.write()
        for args in (("sheets", self.folder), ("near", self.folder, "9999", "камера 2-0001"), ("preview", self.folder)):
            self.ok(*args)
        self.assertIn("600x400", self.ok("prints", self.folder))
        self.ok("render", self.folder)
        out = self.folder / "_отбор"
        facts = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(out / "film.mp4")],
                                          check=True, capture_output=True).stdout)
        video = next(s for s in facts["streams"] if s["codec_type"] == "video")
        self.assertEqual((video["width"], video["height"], video["pix_fmt"]), (1080, 1920, "yuv420p"))
        self.assertAlmostEqual(float(facts["format"]["duration"]), 8.25, delta=.1)
        self.assertTrue(all((self.work / n).is_file() for n in ("sheet_00.jpg", "near_9999.jpg", "preview_0.jpg", "prints.jpg", "check.jpg")))
        self.assertTrue((out / "печать/2_тест_9999.jpg").is_file())
        self.assertEqual(digests(self.folder), self.before, "an original was changed")

    def test_video_shot_keeps_its_rate_and_refuses_a_source_cut(self):
        # Two scenes joined at the second 3; 25 fps.
        ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=3", "-f", "lavfi", "-i", "color=white:s=640x360:r=25:d=3",
               "-filter_complex", "concat=n=2", "-pix_fmt", "yuv420p", self.folder / "v.mp4")
        self.addCleanup((self.folder / "v.mp4").unlink)
        shots = [{"id": "9998"}, {"video": "v.mp4", "at": .2, "cx": [.3, .7]}, {"id": "0001"}]
        self.write(output="video.mp4", shots=shots)
        self.ok("render", self.folder)
        rate = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=avg_frame_rate",
                               "-of", "csv=p=0", str(self.folder / "_отбор/video.mp4")], check=True, capture_output=True, text=True)
        self.assertEqual(rate.stdout.strip(), "25/1")
        for at, text in ((1.6, "a cut of its own at 3.0"), (5, "ends or breaks before")):
            shots[1]["at"] = at
            self.write(shots=shots)
            self.assertIn(text, self.call("preview", self.folder).stderr)

    def test_wrong_film_is_refused_before_rendering(self):
        self.write(output="never.mp4", shots=[{"id": "9998"}, {"id": "777"}])
        done = self.call("render", self.folder)
        self.assertEqual(done.returncode, 1)
        self.assertIn("shot 777: no such photo", done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertFalse((self.folder / "_отбор/never.mp4").exists())


if __name__ == "__main__":
    unittest.main()
