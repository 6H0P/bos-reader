"""Fetches the Qwen voice model the first time it's wanted, checking every file against a known fingerprint."""
import hashlib
import json
import shutil
import ssl
import threading
import urllib.request

DONE = ".complete"


class ModelDownload:
    def __init__(self, manifest, target):
        self.target = target
        self._manifest = json.loads(manifest.read_text()) if manifest.exists() else {"base": "", "files": []}
        self.total = sum(f["size"] for f in self._manifest["files"])
        self._state, self._error, self._done = "idle", "", 0
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def ready(self):
        """Complete downloads are marked. A model that came with the app has no mark, just all its files."""
        return (self.target / DONE).exists() or bool(self._manifest["files"]) and all(
            (self.target / f["path"]).exists() and (self.target / f["path"]).stat().st_size == f["size"]
            for f in self._manifest["files"])

    def status(self):
        if self.ready():
            return {"state": "ready", "done": self.total, "total": self.total, "error": ""}
        done = self._done if self._state == "working" else self._on_disk()
        return {"state": self._state, "done": done, "total": self.total, "error": self._error}

    def _on_disk(self):
        found = 0
        for f in self._manifest["files"]:
            for path in (self.target / f["path"], self.target / (f["path"] + ".part")):
                if path.exists():
                    found += path.stat().st_size
                    break
        return found

    def start(self):
        with self._lock:
            if self._state == "working" or self.ready():
                return
            self._state, self._error, self._done = "working", "", self._on_disk()
            self._stop.clear()
            threading.Thread(target=self._run, daemon=True).start()

    def pause(self):
        self._stop.set()

    def _run(self):
        try:
            self.target.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.target).free < self.total - self._on_disk() + 2 ** 30:
                raise ValueError(f"There isn't enough free space. The voices need about {self.total / 1e9 + 1:.0f} GB.")
            for f in self._manifest["files"]:
                self._fetch(f)
                if self._stop.is_set():
                    self._state = "paused"
                    return
            (self.target / DONE).touch()
            self._state = "idle"
        except ValueError as e:
            self._state, self._error = "failed", str(e)
        except Exception as e:
            print(f"Voice download: {type(e).__name__}: {e}", flush=True)
            self._state, self._error = "failed", "The download was interrupted. Check your connection, then continue."

    def _fetch(self, f):
        path = self.target / f["path"]
        if path.exists() and path.stat().st_size == f["size"]:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        digest, have = hashlib.sha256(), 0
        if part.exists() and part.stat().st_size <= f["size"]:
            with open(part, "rb") as old:
                while chunk := old.read(1 << 22):
                    digest.update(chunk)
                    have += len(chunk)
        if have < f["size"]:
            request = urllib.request.Request(self._manifest["base"] + f["path"], headers={"User-Agent": "BOS-Reader"})
            if have:
                request.add_header("Range", f"bytes={have}-")
            with urllib.request.urlopen(request, timeout=60, context=ssl.create_default_context(cafile=_certificates())) as res:
                if have and res.status != 206:  # the server started over, so we do too
                    self._done -= have
                    digest, have = hashlib.sha256(), 0
                with open(part, "ab" if have else "wb") as out:
                    while have < f["size"] and (chunk := res.read(1 << 20)):
                        if self._stop.is_set():
                            return
                        out.write(chunk)
                        digest.update(chunk)
                        have += len(chunk)
                        self._done += len(chunk)
        if have != f["size"]:
            if have > f["size"]:
                part.unlink()
            raise ConnectionError("incomplete file")
        if digest.hexdigest() != f["sha256"]:
            part.unlink()
            self._done -= have
            raise ValueError("A downloaded file was damaged, so it was thrown away. Continue to fetch it again.")
        part.replace(path)


def _certificates():
    try:
        import certifi
        return certifi.where()
    except ImportError:
        return None
