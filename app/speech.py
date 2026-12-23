"""Generate sentence audio, keeping recent clips on disk."""
import hashlib
import os
import threading
import wave

import numpy as np

SENTENCE_PAUSE = 0.25
PARAGRAPH_PAUSE = 0.6


class Speech:
    def __init__(self, engine, cache_dir, max_bytes=1024 ** 3):
        self.engine, self.dir, self.max_bytes = engine, cache_dir, max_bytes
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _engine_name(self, voice):
        find = getattr(self.engine, "name_for", None)
        return find(voice) if find else self.engine.name

    def _path(self, spoken, voice, ends_para):
        key = "\0".join([self._engine_name(voice), voice, str(int(ends_para)), spoken])
        return self.dir / (hashlib.sha256(key.encode()).hexdigest() + ".wav")

    def ready(self, spoken, voice, ends_para):
        return self._path(spoken, voice, ends_para).exists()

    def cached(self, spoken, voice, ends_para):
        path = self._path(spoken, voice, ends_para)
        try:
            os.utime(path)
            return path
        except FileNotFoundError:
            return None

    def get(self, spoken, voice, ends_para):
        """`spoken` is text that has been through for_speech and pronounce."""
        with self._lock:
            hit = self.cached(spoken, voice, ends_para)
            if hit:
                return hit
            rate = self.engine.sample_rate
            audio = self.engine.synthesize(spoken, voice) if spoken else np.zeros(0, np.float32)
            pause = np.zeros(int(rate * (PARAGRAPH_PAUSE if ends_para else SENTENCE_PAUSE)), np.float32)
            pcm = (np.clip(np.concatenate([audio, pause]), -1, 1) * 32767).astype("<i2")
            path = self._path(spoken, voice, ends_para)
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
