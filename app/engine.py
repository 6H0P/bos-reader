"""The voice engine. To use another, implement `voices` and `synthesize` and swap it in main.py."""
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


class QwenEngine:
    """Qwen3-TTS copying reference voices. Runs in its own process, started when first needed."""
    name = "qwen3-tts-base-2"  # changing this makes saved audio be created again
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
            request = {"text": text, "file": str(self._dir / "voices" / v["file"]), "ref_text": v["text"]}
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
