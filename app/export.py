"""Save a chapter as one M4A file, in the background and one chapter at a time."""
import re
import shutil
import subprocess
import sys
import threading
import traceback
import uuid
import wave

CONVERTER = "/usr/bin/afconvert"  # part of macOS
BITS_PER_SECOND = 64_000


def file_name(title):
    """A name for the chapter's file that's safe on a Mac, a phone or a memory card."""
    name = re.sub(r'[\x00-\x1f/\\:*?"<>|]+', " ", title)
    return (re.sub(r"\s+", " ", name).strip(" .…")[:120].strip(" .…") or "Chapter") + ".m4a"


class Export:
    def __init__(self, speech, folder):
        self.speech, self.dir = speech, folder
        shutil.rmtree(folder, ignore_errors=True)  # left over from last time
        self._lock = threading.Lock()
        self._job = {"state": "idle"}

    def status(self):
        with self._lock:
            return dict(self._job)

    def start(self, clips, voice, name, **about):
        """`clips` is [(spoken text, whether it ends a paragraph)]. False if another chapter is still being exported."""
        with self._lock:
            if self._job["state"] == "working":
                return False
            job = self._job = {"state": "working", "id": uuid.uuid4().hex, "name": name, "done": 0, "total": len(clips), **about}
        threading.Thread(target=self._run, args=(job, clips, voice), daemon=True).start()
        return True

    def cancel(self):
        with self._lock:
            if self._job["state"] == "working":
                self._job = {"state": "idle"}

    def file(self, id):
        job = self.status()
        return (self.dir / f"{id}.m4a", job["name"]) if job["state"] == "done" and job["id"] == id else None

    def _run(self, job, clips, voice):
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            for old in self.dir.glob("*.m4a"):
                old.unlink(missing_ok=True)
            joined, finished = self.dir / f"{job['id']}.wav", self.dir / f"{job['id']}.m4a"
            # Copied as we go, since a long chapter may not all fit in the saved audio at once.
            with wave.open(str(joined), "wb") as out:
                for spoken, ends_para in clips:
                    if self._job is not job:
                        break
                    with wave.open(str(self.speech.get(spoken, voice, ends_para)), "rb") as clip:
                        if not job["done"]:
                            out.setparams(clip.getparams())
                        out.writeframes(clip.readframes(clip.getnframes()))
                    with self._lock:
                        job["done"] += 1
            if self._job is job:
                subprocess.run([CONVERTER, "-f", "m4af", "-d", "aac", "-b", str(BITS_PER_SECOND), "-q", "127", str(joined), str(finished)],
                               check=True, capture_output=True)
            state = "done"
        except Exception:
            traceback.print_exc(file=sys.stderr)
            state = "failed"
        (self.dir / f"{job['id']}.wav").unlink(missing_ok=True)
        with self._lock:
            job["state"] = state
