"""Choosing and planning, no libraries needed — run: python3 -m unittest discover -s ~/.claude/skills/photo-story/tests

Also run on /usr/bin/python3: ADR-012 holds the entry point and these modules to Python 3.9.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

import catalog  # noqa: E402
import film  # noqa: E402
import music  # noqa: E402
import photo  # noqa: E402

MUSIC = {"file": "a.mp3", "bpm": 120, "first": 0.5, "end": 8.5}


def shot(name="IMG_1.JPG", time=0, distances=(), aesthetic=.5, faces=(), width=2000, height=3000):
    return dict(name=name, time=time, dated=True, width=width, height=height, aesthetic=aesthetic,
                faces=[list(f) for f in faces], distances=list(distances))


def face(size=.2, quality=.7, eyes=.4, sharp=100):
    return [.4, .2, size, size, quality, eyes, sharp]


class IdsTest(unittest.TestCase):
    def test_last_number_when_unique(self):
        self.assertEqual(catalog.short_ids(["IMG_0234.JPG", "HB 60-1.jpg"]), {"IMG_0234.JPG": "0234", "HB 60-1.jpg": "1"})

    def test_clash_falls_back_to_stem_then_to_whole_name(self):
        ids = catalog.short_ids(["A_7.jpg", "B_7.jpg", "C_8.jpg", "C_8.heic", "sea.jpg"])
        self.assertEqual(ids, {"A_7.jpg": "A_7", "B_7.jpg": "B_7", "C_8.jpg": "C_8.jpg", "C_8.heic": "C_8.heic", "sea.jpg": "sea"})

    def test_two_cameras_with_one_counter(self):
        ids = catalog.short_ids(["canon/IMG_0001.JPG", "iphone/IMG_0001.JPG", "iphone/IMG_0002.JPG"])
        self.assertEqual(list(ids[n] for n in sorted(ids)), ["canon-0001", "iphone-0001", "0002"])

    def test_ids_never_repeat(self):
        names = ["7.jpg", "A_7.jpg", "8.jpg", "7.png"]
        self.assertEqual(len(set(catalog.short_ids(names).values())), len(names))


class ScoreTest(unittest.TestCase):
    def test_closed_eyes_lose_to_open_ones(self):
        shut, wide = catalog.rate([shot(faces=[face(eyes=.1)]), shot(faces=[face(eyes=.4)])])
        self.assertLess(shut["score"], wide["score"])

    def test_small_background_face_does_not_vote(self):
        alone, crowd = catalog.rate([shot(faces=[face()]), shot(faces=[face(), face(size=.05, quality=0, eyes=.1)])])
        self.assertEqual(alone["score"], crowd["score"])

    def test_no_faces_at_all(self):
        self.assertEqual(catalog.rate([shot(), shot()])[0]["score"], .5)

    def test_series_breaks_on_a_pause_and_on_a_new_scene(self):
        photos = [shot(time=0), shot(time=1, distances=[.1]), shot(time=100, distances=[.1, .1]), shot(time=101, distances=[.9, .9, .9])]
        self.assertEqual(catalog.series(photos), [[0, 1], [2], [3]])


class FilmTest(unittest.TestCase):
    def setUp(self):
        self.photos = catalog.rate([shot("IMG_{}.JPG".format(n)) for n in (1, 2, 3)] + [shot("IMG_4.JPG", width=3000, height=2000)])
        for p in self.photos:
            p["id"] = p["name"][4]
        self.film = {"output": "x.mp4", "music": dict(MUSIC), "shots": [{"id": "1"}, {"id": "2"}, {"id": "3"}]}

    def found(self, **changes):
        return " | ".join(film.problems(dict(self.film, **changes), self.photos))

    def test_cuts_lie_on_the_grid(self):
        self.assertEqual(film.cuts(self.film), [0.0, 2.5, 4.5, 8.5])
        self.assertEqual(self.found(), "")

    def test_mistakes_are_named(self):
        for shots, text in (([{"id": "1"}, {"id": "9"}], "shot 9: no such photo"),
                            ([{"id": "1"}, {"id": "1"}], "used twice"),
                            ([{"id": "1"}, {"id": "2", "zom": 1}], "unknown keys: zom"),
                            ([{"id": "1"}, {"id": "2", "pan": [.2, 1.4]}], "pan needs"),
                            ([{"id": "1"}, {"id": "2", "bars": .3}], "bars needs"),
                            ([{"id": "1"}, {"id": "4", "fit": [.5, 0, .6, 1]}], "outside the photo"),
                            ([{"id": "1"}, {"id": "4", "fit": [.4, 0, .1, 1]}], "taller than the frame"),
                            ([{"id": "1"}, {"id": "4", "fit": [0, 0, 1, 1], "cx": .5}], "fit excludes")):
            self.assertIn(text, self.found(shots=shots))

    def test_video_shots(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "v.mp4").touch()
            for extra, text in (({"at": 3, "cx": [.2, .6]}, ""), ({"at": 3, "cx": .4, "cy": .5, "zoom": .8}, ""),
                                ({}, "at needs"), ({"at": 1, "cx": [.2, 2]}, "cx needs"), ({"at": 1, "cx": []}, "cx needs"),
                                ({"at": 1, "fit": [0, 0, 1, 1]}, "unknown keys: fit"), ({"at": 1, "video": "no.mp4"}, "no such video")):
                shots = [{"id": "1"}, dict({"video": "v.mp4"}, **extra), {"id": "2"}]
                found = " | ".join(film.problems(dict(self.film, shots=shots), self.photos, folder))
                self.assertIn(text, found) if text else self.assertEqual(found, "")

    def test_shots_against_the_length_of_the_music(self):
        self.assertIn("too long", self.found(shots=[{"id": "1", "bars": 4}, {"id": "2"}]))
        self.assertIn("goes on for", self.found(music=dict(MUSIC, end=60)))

    def test_output_stays_in_the_selection_folder(self):
        for name in ("../x.mp4", "/tmp/x.mp4", "x.mov", ""):
            self.assertIn("output:", self.found(output=name))
        self.assertIn("without a slash", self.found(prints=[{"id": "1", "name": "../x"}]))

    def test_the_example_of_the_skill_text_is_valid(self):
        example = json.loads(re.search(r"```json\n(.*?)```", (SKILL / "SKILL.md").read_text(encoding="utf-8"), re.S).group(1))
        used = {s["id"] for s in example["shots"] if "id" in s} | {p["id"] for p in example["prints"]}
        photos = [dict(shot(width=3000, height=2000), id=i) for i in used]
        example["music"]["end"] = film.cuts(example)[-2] + 4  # six shots do not fill a whole track
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "party.mp4").touch()
            self.assertEqual(film.problems(example, photos, folder), [])


class MusicTest(unittest.TestCase):
    PAGE = """<div data-controller="audio-player" data-audio-player-item-id-value="849"></div>
      <h2 class="item-grid-card__title"> Light &amp; Up </h2><p class="item-grid-music-preview__author"> by Some One </p>
      <a class="meta-links__link" href="/x/">Jazz Funk</a><div data-test-id="duration"> 1:34 </div>"""

    def test_listing(self):
        self.assertEqual(music.parse(self.PAGE), [dict(id="849", title="Light & Up", author="Some One", tags=["Jazz Funk"], length="1:34")])
        self.assertEqual(music.parse("<html></html>"), [])

    def test_section_and_number_are_checked_before_any_request(self):
        for call in (lambda: music.search(["../../x"]), lambda: music.search(["https://example.com"]),
                     lambda: music.download(["1/../2"], Path("/nowhere"))):
            self.assertRaises(catalog.Refusal, call)


class EntryTest(unittest.TestCase):
    def test_help_needs_no_library(self):
        done = subprocess.run([sys.executable, str(SKILL / "scripts/photo.py"), "--help"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_missing_uv_is_a_plain_message(self):
        with tempfile.TemporaryDirectory() as empty:
            done = subprocess.run([sys.executable, str(SKILL / "scripts/photo.py"), "scan", empty], capture_output=True,
                                  text=True, env={"PATH": empty, "HOME": os.environ["HOME"]})
        self.assertEqual((done.returncode, done.stderr.strip()), (1, "uv not found: brew install uv"))

    def test_every_command_of_the_docstring_parses(self):
        for line in re.findall(r"^photo\.py (\S.*?)(?:   |$)", photo.__doc__, re.M):
            words = re.sub(r"[\[\]<>.|]|--best", " ", line).split()
            self.assertTrue(photo.parser().parse_args(words).command, line)

    def test_libraries_are_pinned_exactly(self):
        for line in (SKILL / "scripts/requirements.txt").read_text().split():
            self.assertRegex(line, r"^[a-z0-9-]+==[0-9.]+$")


if __name__ == "__main__":
    unittest.main()
