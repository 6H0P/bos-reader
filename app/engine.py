"""Voice engines. To add another, implement `voices` and `synthesize` and swap it in main.py."""
import base64
import json
import os
import re
import subprocess
import threading
from typing import Protocol

import numpy as np


class Engine(Protocol):
    name: str
    sample_rate: int

    def voices(self) -> list[dict]: ...
    def synthesize(self, text: str, voice: str) -> np.ndarray: ...


class KokoroEngine:
    name = "kokoro-v1.0"
    sample_rate = 24000
    _GROUPS = {"af": "Kokoro (fast): American women", "am": "Kokoro (fast): American men",
               "bf": "Kokoro (fast): British women", "bm": "Kokoro (fast): British men"}

    def __init__(self, model_dir):
        self._dir = model_dir
        self._model = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self._model is None:
                from kokoro_onnx import Kokoro
                self._model = Kokoro(str(self._dir / "kokoro-v1.0.onnx"),
                                     str(self._dir / "voices-v1.0.bin"))
            return self._model

    def voices(self):
        return [{"id": v, "name": v[3:].title(), "group": self._GROUPS[v[:2]]}
                for v in self.load().get_voices() if v[:2] in self._GROUPS]

    def synthesize(self, text, voice):
        lang = "en-gb" if voice.startswith("b") else "en-us"
        model = self.load()
        if "\u27e6" not in text:
            return model.create(text, voice=voice, lang=lang)[0]
        # Text in \u27e6...\u27e7 is already phonetic. Convert the rest and join them up.
        parts = [p if i % 2 else (model.tokenizer.phonemize(p, lang) if re.search(r"\w", p) else p)
                 for i, p in enumerate(re.split(r"[\u27e6\u27e7]", text))]
        phonemes = re.sub(r"\s+", " ", " ".join(parts)).strip()
        phonemes = re.sub(r"\s+([,.;:!?\u201d)])", r"\1", phonemes)
        return model.create(phonemes, voice=voice, lang=lang, is_phonemes=True)[0]


class QwenEngine:
    """Qwen3-TTS copying reference voices. Runs in its own process, started when first needed."""
    name = "qwen3-tts-base-1"
    sample_rate = 24000

    def __init__(self, qwen_dir, model, python, packages=None):
        self._dir, self._model, self._python = qwen_dir, model, python
        self._packages = {"PYTHONPATH": packages} if packages else {}
        self._proc = None
        self._lock = threading.Lock()
        found = qwen_dir / "voices.json"
        self.supported = python.exists() and found.exists()
        self._all = {v["id"]: v for v in json.loads(found.read_text())} if self.supported else {}

    @property
    def _voices(self):
        """Empty until the model has been downloaded."""
        return self._all if self._model.ready() else {}

    def voices(self):
        return [{"id": v["id"], "name": v["name"], "group": v["group"]} for v in self._voices.values()]

    def _start(self):
        self._proc = subprocess.Popen(
            [str(self._python), "-u", str(self._dir / "worker.py"), str(self._model.target)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={**os.environ, "HF_HUB_OFFLINE": "1", **self._packages})
        if not self._answer().get("ready"):
            raise RuntimeError("Qwen didn't start.")

    def _answer(self):
        line = self._proc.stdout.readline()
        if not line:
            self.close()
            raise RuntimeError("Qwen stopped unexpectedly.")
        return json.loads(line)

    def close(self):
        proc, self._proc = self._proc, None
        if proc and proc.poll() is None:
            proc.kill()
        if proc:
            proc.wait()

    def synthesize(self, text, voice):
        v = self._voices[voice]
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._start()
            request = {"text": text, "file": str(self._dir / "voices" / v["file"]), "ref_text": v.get("text")}
            try:
                self._proc.stdin.write(json.dumps(request).encode() + b"\n")
                self._proc.stdin.flush()
            except BrokenPipeError:
                self.close()
                raise RuntimeError("Qwen stopped unexpectedly.")
            answer = self._answer()
        if "error" in answer:
            raise RuntimeError(answer["error"])
        return np.frombuffer(base64.b64decode(answer["pcm"]), "<i2").astype(np.float32) / 32767

    def respell(self, say):
        """Qwen reads letters, not phonetic symbols, and may spell out capitals."""
        if len(say) > 2 and say[0] == say[-1] == "/":
            return ipa_to_letters(say[1:-1])
        return re.sub(r"[A-Z]{2,}", lambda m: m.group().lower(), say) if "-" in say else say


_LETTERS = {"dʒ": "j", "tʃ": "ch", "oʊ": "oh", "əʊ": "oh", "eɪ": "ay", "aɪ": "eye", "aʊ": "ow", "ɔɪ": "oy",
            "iː": "ee", "uː": "oo", "ɑː": "ah", "ɔː": "aw", "ɜː": "er", "O": "oh", "A": "ay", "I": "eye", "W": "ow",
            "Y": "oy", "ʤ": "j", "ʧ": "ch", "i": "ee", "u": "oo", "ɑ": "ah", "ɒ": "o", "ɔ": "aw", "ə": "uh",
            "ɐ": "uh", "ɚ": "er", "ɜ": "er", "ɛ": "eh", "e": "eh", "æ": "a", "ʌ": "uh", "ɪ": "ih", "ʊ": "oo", "a": "ah",
            "o": "oh", "ɹ": "r", "r": "r", "ɾ": "t", "ʃ": "sh", "ʒ": "zh", "θ": "th", "ð": "th", "ŋ": "ng",
            "j": "y", "ɡ": "g", "x": "kh", "ɫ": "l"}


def ipa_to_letters(ipa):
    """Rough plain-English spelling of phonetic symbols."""
    out, i = "", 0
    while i < len(ipa):
        for size in (2, 1):
            if ipa[i:i + size] in _LETTERS:
                out += _LETTERS[ipa[i:i + size]]
                i += size
                break
        else:
            out += ipa[i] if ipa[i].isascii() and (ipa[i].isalpha() or ipa[i] in " -") else ""
            i += 1
    return out


class Engines:
    """Several engines behind one voice list."""
    sample_rate = 24000

    def __init__(self, *engines):
        self._engines = engines

    def _for(self, voice):
        return next(e for e in self._engines if any(v["id"] == voice for v in e.voices()))

    def voices(self):
        return [v for e in self._engines for v in e.voices()]

    def name_for(self, voice):
        return self._for(voice).name

    def synthesize(self, text, voice):
        return self._for(voice).synthesize(text, voice)

    def respell(self, say, voice):
        engine = self._for(voice)
        return engine.respell(say) if hasattr(engine, "respell") else say

    def close(self):
        for e in self._engines:
            if hasattr(e, "close"):
                e.close()
