"""Runs Qwen3-TTS in its own process. Reads one JSON request per line, answers with one JSON line.

Request: {"text", "file", "ref_text"}. Answer: {"pcm": base64 16-bit mono 24 kHz} or {"error"}.
"ref_text" is what is said in "file", word for word. Without it the model copies only the sound of the voice and
guesses the accent, so British voices turned American in about one sentence in ten.
"""
import base64
import json
import os
import select
import sys

IDLE_SECONDS = 15 * 60  # then exit, to give the memory back
TOKENS_PER_SECOND = 12.5

answers = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)  # libraries print to stdout; keep that out of the answers


def say(data):
    answers.write(json.dumps(data) + "\n")
    answers.flush()


def main(model_dir):
    import mlx.core as mx
    import numpy as np
    from mlx_audio.tts import load
    model = load(model_dir)
    say({"ready": True})

    def speak(req):
        # Slow speech is about 8 characters a second. Far past that, the voice has run away.
        seconds = 4 + len(req["text"]) / 8
        limit = int(seconds * TOKENS_PER_SECOND)
        best = None
        for seed in (7, 8, 9):
            mx.random.seed(seed)
            parts = list(model.generate(text=req["text"], ref_audio=req["file"], ref_text=req["ref_text"],
                                        lang_code="english", max_tokens=limit))
            audio = np.concatenate([np.array(p.audio).reshape(-1) for p in parts]) if parts else np.zeros(0)
            loud = np.flatnonzero(np.abs(audio) > 0.01)
            if not len(loud):
                continue
            ran_away = len(audio) / model.sample_rate > seconds - 0.5
            audio = audio[max(0, loud[0] - 1200):loud[-1] + 2400]
            if best is None or len(audio) < len(best):
                best = audio
            if not ran_away:
                return audio
        if best is None:
            raise RuntimeError("no speech came out")
        return best

    buffer = b""
    while True:
        while b"\n" not in buffer:
            if not select.select([0], [], [], IDLE_SECONDS)[0]:
                return
            chunk = os.read(0, 65536)
            if not chunk:
                return
            buffer += chunk
        line, buffer = buffer.split(b"\n", 1)
        try:
            pcm = (np.clip(speak(json.loads(line)), -1, 1) * 32767).astype("<i2").tobytes()
            say({"pcm": base64.b64encode(pcm).decode()})
        except Exception as e:
            say({"error": f"{type(e).__name__}: {e}"})
        mx.clear_cache()


main(sys.argv[1])
