"""Generate sentence audio, keeping recent clips on disk."""
import hashlib
import os
import re
import threading
import wave

import numpy as np

SENTENCE_PAUSE = 0.25
PARAGRAPH_PAUSE = 0.6
HEADING_PAUSE = 0.9
DASH_PAUSE = 0.4
COLON_PAUSE = 0.5
TITLE_COLON_PAUSE = 0.55  # added to the little the voice leaves, between a title and the subtitle on the next line
REACH = 0.05  # how far from where a dash should be to look for its silence, as a share of the speech
_PAUSES = (SENTENCE_PAUSE, PARAGRAPH_PAUSE, HEADING_PAUSE)
PLAIN, PARAGRAPH, HEADING = range(3)  # what a clip is the end of


def quiet_spots(audio, rate) -> tuple[list[tuple[int, int]], np.ndarray]:
    """The silences between words, as (start, end) samples, and how much speech there's been by each 10 ms."""
    step = rate // 100
    level = np.sqrt((audio[:len(audio) // step * step].reshape(-1, step) ** 2).mean(1))
    if not len(level) or not level.max():
        return [], np.zeros(0)
    quiet = level < max(0.004, 0.03 * np.percentile(level, 95))
    edges = np.flatnonzero(np.diff(np.concatenate([[False], quiet, [False]]).astype(int)))
    spots = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if a and b < len(quiet)]
    return [(a * step, b * step) for a, b in spots if b - a >= 9], np.cumsum(~quiet)


def _wanted(line, mark):
    """How many seconds to pause at some punctuation, or 0 to leave it to the voice."""
    if ":" in mark[0] and not line[mark.end():mark.end() + 1].isalnum():  # not 10:30
        return COLON_PAUSE
    return DASH_PAUSE if "—" in mark[0] else 0


def lengthen_pauses(line, audio, rate):
    """Lengthens the silence at each dash and colon when the voice hurried over it.

    The place is found by how much of the line comes before it. If there's no clear silence near there, nothing changes,
    so a word is never pulled apart.
    """
    # A number takes about as long to say as four letters a digit.
    length = lambda s: sum(4 if c.isdigit() else c.isalpha() for c in s)
    marks = [(length(line[:m.start()]) / max(1, length(line)), _wanted(line, m)) for m in re.finditer(r"[^\w\s'’-]+(?:\s+[^\w\s]+)*", line)]
    marks = [(share, wanted) for share, wanted in marks if 0 < share < 1]
    if not any(wanted for _, wanted in marks):
        return audio
    spots, spoken = quiet_spots(audio, rate)
    if not spots:
        return audio
    step, total = rate // 100, spoken[-1]
    reach, longer = max(25, REACH * total), {}
    for a, b in spots:
        # Each silence belongs to the nearest mark, so one at a comma isn't mistaken for a dash.
        off, wanted, share = min((abs(spoken[a // step] - share * total), wanted, share) for share, wanted in marks)
        if wanted and off <= reach and b - a > longer.get(share, (0, 0))[0]:
            longer[share] = (b - a, (a + b) // 2, int(rate * wanted))
    longer = {middle: wanted - now for now, middle, wanted in longer.values() if now < wanted}
    parts, begin = [], 0
    for at, more in sorted(longer.items()):
        parts += [audio[begin:at], np.zeros(more, audio.dtype)]
        begin = at
    return np.concatenate([*parts, audio[begin:]])


class Speech:
    def __init__(self, engine, cache_dir, max_bytes=1024 ** 3):
        self.engine, self.dir, self.max_bytes = engine, cache_dir, max_bytes
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, spoken, voice, ends):
        key = "\0".join([self.engine.name, voice, str(int(ends)), spoken])
        if re.search(r"—|:(?!\w)", spoken):
            key += "\0pauses-2"  # changing this makes audio with dashes and colons be created again
        return self.dir / (hashlib.sha256(key.encode()).hexdigest() + ".wav")

    def ready(self, spoken, voice, ends):
        return self._path(spoken, voice, ends).exists()

    def cached(self, spoken, voice, ends):
        path = self._path(spoken, voice, ends)
        try:
            os.utime(path)
            return path
        except FileNotFoundError:
            return None

    def get(self, spoken, voice, ends):
        """`spoken` is text that has been through for_speech and pronounce. Each line but the last is a subhead."""
        with self._lock:
            hit = self.cached(spoken, voice, ends)
            if hit:
                return hit
            rate = self.engine.sample_rate
            silence = lambda seconds: np.zeros(int(rate * seconds), np.float32)
            parts = []
            for line in spoken.split("\n") if spoken else []:
                if parts:
                    parts.append(silence(TITLE_COLON_PAUSE if after_colon else HEADING_PAUSE))
                after_colon = line.endswith(":")
                parts.append(lengthen_pauses(line, self.engine.synthesize(line, voice), rate))
            parts.append(silence(_PAUSES[ends]))
            pcm = (np.clip(np.concatenate(parts), -1, 1) * 32767).astype("<i2")
            path = self._path(spoken, voice, ends)
            tmp = path.with_suffix(".tmp")
            with wave.open(str(tmp), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes(pcm.tobytes())
            tmp.replace(path)
            self._prune()
            return path

    def _prune(self):
        files = sorted(((p.stat().st_mtime, p.stat().st_size, p) for p in self.dir.glob("*.wav")),
                       key=lambda f: f[0])
        total = sum(f[1] for f in files)
        for _, size, path in files[:-20]:  # never drop clips that may be playing
            if total <= self.max_bytes:
                break
            path.unlink(missing_ok=True)
            total -= size
