"""Free music from mixkit.co and the beat grid of any track. numpy is needed for the grid only."""
import html
import re
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from catalog import Refusal

SITE = "https://mixkit.co/free-stock-music/{}/"
TRACK = "https://assets.mixkit.co/music/{0}/{0}.mp3"
RATE, HOP = 22050, 256


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "photo-story/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=60) as answer:
            return answer.read()
    except (urllib.error.URLError, TimeoutError) as error:
        raise Refusal("{}: {}".format(url, error))


def parse(page):
    """Tracks of one listing page: id, title, author, tags, duration."""
    tracks = []
    for block in re.split(r'(?=<div[^>]+data-controller="audio-player")', page)[1:]:
        def field(pattern):
            found = re.search(pattern, block, re.S)
            return " ".join(html.unescape(found.group(1)).split()) if found else ""

        number = field(r'data-audio-player-item-id-value="(\d+)"')
        title = field(r'item-grid-card__title">(.*?)</h2>')
        if number and title:
            tags = [html.unescape(t).strip() for t in re.findall(r'class="meta-links__link"[^>]*>([^<]+)</a>', block)]
            tracks.append(dict(id=number, title=title, author=re.sub(r"^by ", "", field(r'preview__author">(.*?)</p>')),
                               tags=tags, length=field(r'data-test-id="duration">(.*?)</div>')))
    return tracks


def search(sections):
    """`jazz` is a genre page, `mood/happy` and `tag/birthday` are the other two kinds."""
    for section in sections:
        if not re.fullmatch(r"[a-z0-9-]+(/[a-z0-9-]+)?", section):
            raise Refusal("not a section of the site: " + section)
    with ThreadPoolExecutor(6) as pool:
        pages = list(pool.map(lambda s: fetch(SITE.format(s)).decode("utf-8", "replace"), sections))
    found = {}
    for page in pages:
        for track in parse(page):
            found.setdefault(track["id"], track)
    if not found:
        raise Refusal("no tracks parsed: the section is empty or the site changed its markup")
    return list(found.values())


def download(numbers, folder):
    if any(not n.isdigit() for n in numbers):
        raise Refusal("a track is named by its number from `music search`")

    def one(number):
        path = folder / "mixkit-{}.mp3".format(number)
        if not path.is_file():
            path.write_bytes(fetch(TRACK.format(number)))
        return path

    with ThreadPoolExecutor(6) as pool:
        return list(pool.map(one, numbers))


def grid(path):
    """Tempo, first strong beat and the end of the sound. `regular` compares tracks; below about 0.5 the grid is doubtful."""
    import numpy as np

    done = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"],
                          capture_output=True)
    sound = np.frombuffer(done.stdout, np.float32)
    if done.returncode or len(sound) < RATE * 5:
        raise Refusal("{}: not a track longer than five seconds {}".format(path, done.stderr.decode()[:200]))

    frames = np.lib.stride_tricks.sliding_window_view(np.pad(sound, 512), 1024)[::HOP]
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(1024).astype(np.float32), axis=1))
    rise = np.maximum(np.diff(np.log1p(spectrum), axis=0), 0).sum(1)
    rise = np.maximum(rise - np.convolve(rise, np.ones(87) / 87, "same"), 0)
    bass = spectrum[1:, :6].sum(1)  # up to about 130 Hz

    # Half steps first, then hundredths around the best: a full fine sweep is a hundred times slower.
    fps, at = RATE / HOP, np.arange(len(rise)) + 1

    def fit(bpm):
        turn = 2j * np.pi * at * bpm / 60 / fps
        return (abs((rise * np.exp(-turn)).sum()) + 0.5 * abs((rise * np.exp(-2 * turn)).sum())) / rise.sum()

    # The peak is narrower than half a bpm on a long track, so the coarse sweep reads its first 30 seconds.
    head = min(len(rise), int(30 * fps))
    full = rise, at
    rise, at = rise[:head], at[:head]
    rough = sorted(np.arange(70, 160, 0.25), key=fit)[-5:]
    rise, at = full
    bpm = max((b for r in rough for b in np.arange(r - 0.5, r + 0.51, 0.02)), key=fit)
    beat = 60 / bpm
    phase = np.angle((rise * np.exp(2j * np.pi * at * bpm / 60 / fps)).sum()) / (2 * np.pi) * beat % beat

    def bass_at(offset):
        times = np.arange(phase + offset * beat, len(sound) / RATE - 1, 4 * beat)
        return np.mean([bass[int(t * fps):int((t + 0.12) * fps) + 1].mean() for t in times])

    first = phase + max(range(4), key=bass_at) * beat
    half = RATE // 2
    loud = np.array([np.sqrt((sound[n:n + half] ** 2).mean()) for n in range(0, len(sound), half)])
    end = min(len(sound) / RATE, (np.flatnonzero(loud > loud.max() * 0.02)[-1] + 1) / 2 + 0.2)
    level = [part.mean() for part in np.array_split(loud, 12)]
    return dict(bpm=round(float(bpm), 2), first=round(float(first), 3), end=round(float(end), 1),
                regular=round(float(fit(bpm)), 2), bars=round(float((end - first) / beat / 4), 1),
                shape="".join("▁▂▃▄▅▆▇█"[min(7, int(8 * v / max(level)))] for v in level))
