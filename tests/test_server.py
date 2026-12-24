import io, wave
import numpy as np
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.speech import Speech
from tests.test_text_epub import make_epub

class FakeEngine:
    name, sample_rate = "fake", 24000
    def __init__(self): self.calls = []
    def voices(self): return [{"id": "v", "name": "V", "group": "G"}]
    def synthesize(self, text, voice):
        self.calls.append(text)
        return np.zeros(2400, np.float32)

@pytest.fixture
def ctx(tmp_path):
    e = FakeEngine()
    return e, TestClient(create_app(e, tmp_path), base_url="http://localhost", headers={"X-Reader": "1"})

def test_paste_listen_resume_delete(ctx):
    e, c = ctx
    id = c.post("/api/docs/text", json={"text": "Hello there, my good old friend.\n\n* * *\n\nBye."}).json()["id"]
    d = c.get(f"/api/docs/{id}").json()
    assert d["sentences"] == 3 and d["title"] == "Hello there, my good old friend."
    assert len(c.get(f"/api/docs/{id}/chapters/0").json()) == 3
    for _ in range(2):
        r = c.get(f"/api/docs/{id}/audio/0?voice=v")
        assert r.status_code == 200 and wave.open(io.BytesIO(r.content)).getframerate() == 24000
    assert c.get(f"/api/docs/{id}/audio/1?voice=v").status_code == 200
    assert e.calls == ["Hello there, my good old friend."]  # cached; the scene break is silent
    assert c.put(f"/api/docs/{id}/position", json={"position": 2}).status_code == 200
    assert c.put(f"/api/docs/{id}/position", json={"position": 3}).status_code == 404
    assert c.get(f"/api/docs/{id}").json()["position"] == 2
    assert c.get(f"/api/docs/{id}/audio/9?voice=v").status_code == 404
    assert c.get(f"/api/docs/{id}/audio/0?voice=../x").status_code == 404
    assert c.delete(f"/api/docs/{id}").status_code == 200
    assert c.get(f"/api/docs/{id}/chapters/0").json() == []

def test_collections(ctx, tmp_path):
    _, c = ctx
    a, b = (c.post("/api/docs/text", json={"title": t, "text": "Some words."}).json()["id"] for t in ("A", "B"))
    put = lambda id, name: c.put(f"/api/docs/{id}/collection", json={"name": name})
    listed = lambda: {d["title"]: d["collection"] for d in c.get("/api/docs").json()}
    assert listed() == {"A": "", "B": ""}
    assert put(a, "  History ").json() == {"collection": "History"}
    assert put(b, "history").json() == {"collection": "History"}  # joins the one that's there
    assert c.get(f"/api/docs/{b}").json()["collection"] == "History"
    assert put(b, "").status_code == 200 and put(a, "HISTORY").json() == {"collection": "HISTORY"}
    assert listed() == {"A": "HISTORY", "B": ""}
    assert put("gone", "X").status_code == 404 and put(a, "x" * 61).status_code == 422
    c.delete(f"/api/docs/{a}")
    assert listed() == {"B": ""}
    import sqlite3
    with sqlite3.connect(tmp_path / "library.db") as db:
        assert db.execute("SELECT count(*) FROM collections").fetchone()[0] == 0
        # What 0.3 runs to add a document. It must keep working, so that going back a version is safe.
        db.execute("INSERT INTO docs VALUES(?,?,?,?,?,0,?,?)", ("old", "Old", "", 1, 1, 1, 1))
    assert listed() == {"B": "", "Old": ""}

def test_files(ctx):
    _, c = ctx
    up = lambda name, data: c.post("/api/docs/file", files={"file": (name, data)})
    id = up("b.EPUB", make_epub()).json()["id"]
    assert [x["title"] for x in c.get(f"/api/docs/{id}").json()["chapters"]] == ["First", "Third"]
    assert up("n.txt", "caf\xe9 time".encode("cp1252")).status_code == 200
    assert up("n.txt", b"  ").status_code == 400
    assert up("n.epub", b"junk").status_code == 400
    assert up("n.docx", b"x").status_code == 415
    assert up("n.PDF", b"x").status_code == 400

def test_styles(ctx, tmp_path):
    _, c = ctx
    body = f"<html><body><h2>Sub</h2><blockquote><p>{'A sentence that is long enough. ' * 2}</p></blockquote><p>Plain.</p></body></html>"
    id = c.post("/api/docs/file", files={"file": ("b.epub", make_epub(body=body))}).json()["id"]
    styles = lambda: [s["style"] for s in c.get(f"/api/docs/{id}/chapters/0").json()]
    assert styles() == ["heading", "quote", "quote", "", ""]
    import sqlite3
    with sqlite3.connect(tmp_path / "library.db") as db:
        db.execute("DROP TABLE styles")  # a library from before 0.8
    c = TestClient(create_app(FakeEngine(), tmp_path), base_url="http://localhost", headers={"X-Reader": "1"})
    assert styles() == [""] * 5
    assert c.delete(f"/api/docs/{id}").status_code == 200

def test_marks_and_importing_again(ctx, tmp_path):
    _, c = ctx
    body = "<html><body><h2>Sub</h2><p>A line that <i>goes on</i> and on,<br/>then another long line. <i>Next</i> comes one more sentence.</p></body></html>"
    up = lambda body: c.post("/api/docs/file", files={"file": ("b.epub", make_epub(body=body))}).json()["id"]
    lines = lambda: c.get(f"/api/docs/{id}/chapters/0").json()
    id = up(body)
    assert [s["marks"] for s in lines()][:3] == [[], [[12, 19, "i"], [28, 28, "br"]], [[0, 4, "i"]]]
    c.put(f"/api/docs/{id}/position", json={"position": 2})
    c.put(f"/api/docs/{id}/title", json={"title": "Mine"})
    import sqlite3
    with sqlite3.connect(tmp_path / "library.db") as db:
        db.execute("DELETE FROM marks")
        db.execute("DELETE FROM styles")
    before = lines()
    assert not any(s["marks"] or s["style"] for s in before)
    assert up(body) == id  # the same words, so the copy that's here is improved
    assert lines()[0]["style"] == "heading" and lines()[1]["marks"]
    assert [s["text"] for s in lines()] == [s["text"] for s in before]
    d = c.get(f"/api/docs/{id}").json()
    assert (d["position"], d["title"], len(c.get("/api/docs").json())) == (2, "Mine", 1)
    assert up(body.replace("another", "a different")) != id
    c.delete(f"/api/docs/{id}")
    with sqlite3.connect(tmp_path / "library.db") as db:
        assert db.execute("SELECT count(*) FROM marks WHERE doc=?", (id,)).fetchone()[0] == 0

def test_other_sites_are_refused(ctx):
    _, c = ctx
    assert c.post("/api/docs/text", json={"text": "x"}, headers={"X-Reader": ""}).status_code == 403
    assert c.get("/api/docs", headers={"Host": "evil.example"}).status_code == 400

def test_cache_is_trimmed(tmp_path):
    s = Speech(FakeEngine(), tmp_path / "a", max_bytes=0)
    for i in range(25): s.get(f"line {i}", "v", False)
    assert len(list((tmp_path / "a").glob("*.wav"))) == 20

def test_pronunciations(ctx):
    e, c = ctx
    id = c.post("/api/docs/text", json={"text": "Raskolnikov's landlady waited below, as usual."}).json()["id"]
    url = f"/api/docs/{id}/audio/0?voice=v"
    c.get(url)
    assert c.put("/api/pronunciations", json={"word": "raskolnikov", "say": "rass-KOL-nih-koff"}).status_code == 200
    c.get(url)
    assert e.calls[-1] == "rass-KOL-nih-koff's landlady waited below, as usual."
    assert c.put("/api/pronunciations", json={"word": "x", "say": " "}).status_code == 400
    assert c.put("/api/pronunciations", json={"word": "©", "say": "copyright"}).status_code == 200
    assert c.put("/api/pronunciations", json={"word": ".", "say": "dot"}).status_code == 400
    assert c.get("/api/pronunciations/preview", params={"word": "Fyodor", "say": "/abc/", "voice": "v"}).status_code == 200
    assert e.calls[-1] == "⟦abc⟧"
    assert c.request("DELETE", "/api/pronunciations", params={"word": "Raskolnikov"}).status_code == 200
    assert "raskolnikov" not in [p["word"] for p in c.get("/api/pronunciations").json()]

def test_prepare_reports_what_is_ready(ctx):
    e, c = ctx
    id = c.post("/api/docs/text", json={"text": "This is the first sentence here. This is the second sentence here."}).json()["id"]
    ready = f"/api/docs/{id}/chapters/0/ready?voice=v"
    assert c.get(ready).json() == []
    r = c.get(f"/api/docs/{id}/audio/1?voice=v&prepare=true")
    assert r.status_code == 204 and not r.content
    assert c.get(ready).json() == [1]
    assert c.get(f"/api/docs/{id}/chapters/0/ready?voice=nope").status_code == 404

def test_voices_wait_for_the_model_and_get_spellings():
    from app.engine import QwenEngine
    from pathlib import Path
    class Model:
        here = False
        def ready(self): return self.here
    model = Model()
    q = QwenEngine(Path("nowhere"), model, Path("nowhere"))
    q._all = {"q": {"id": "q", "name": "Q", "group": "G"}}
    assert q.voices() == []
    model.here = True
    assert [v["id"] for v in q.voices()] == ["q"]
    assert q.respell("/blˈɛz/") == "blehz" and q.respell("pass-KAL") == "pass-kal" and q.respell("NASA") == "NASA"

def test_old_starter_names_are_respelled(tmp_path):
    import sqlite3
    from app.library import Library, _STARTER_WORDS
    db = tmp_path / "l.db"
    Library(db)
    with sqlite3.connect(db) as c:
        c.execute("UPDATE pronunciations SET say=? WHERE word='Fyodor'", (_STARTER_WORDS[0][2],))
        c.execute("UPDATE pronunciations SET say='mine' WHERE word='Pascal'")
    says = {p["word"]: p["say"] for p in Library(db).pronunciations()}
    assert says["Fyodor"] == "Fyoh-dor" and says["Pascal"] == "mine"

def test_model_download_resumes_and_checks(tmp_path, monkeypatch):
    import hashlib, json, time
    from app import model_download as m
    data = {"a.json": b"{}", "sub/big.bin": bytes(range(256)) * 9000}
    manifest = tmp_path / "model.json"
    good = [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in data.items()]
    manifest.write_text(json.dumps({"base": "http://x/", "files": good}))
    asked = []
    class Res(io.BytesIO):
        status = 200
    def urlopen(req, **_):
        start = int((req.get_header("Range") or "bytes=0-")[6:-1])
        asked.append((req.full_url, start))
        r = Res(data[req.full_url[9:]][start:])
        r.status = 206 if start else 200
        return r
    monkeypatch.setattr(m.urllib.request, "urlopen", urlopen)
    def run(d):
        d.start()
        for _ in range(500):
            if d.status()["state"] != "working": return d.status()
            time.sleep(.01)
    d = m.ModelDownload(manifest, tmp_path / "model")
    (tmp_path / "model/sub").mkdir(parents=True)
    (tmp_path / "model/sub/big.bin.part").write_bytes(data["sub/big.bin"][:1000])
    assert d.status()["state"] == "idle" and d.status()["done"] == 1000 and not d.ready()
    assert run(d)["state"] == "ready" and d.ready()
    assert asked == [("http://x/a.json", 0), ("http://x/sub/big.bin", 1000)]
    assert (tmp_path / "model/sub/big.bin").read_bytes() == data["sub/big.bin"]
    data["a.json"] = b"[]"  # same size, wrong content
    bad = m.ModelDownload(manifest, tmp_path / "other")
    assert run(bad)["state"] == "failed" and "damaged" in bad.status()["error"]
    assert not (tmp_path / "other/a.json").exists() and not bad.ready()


def test_page_files_are_never_stale(tmp_path):
    from app.main import create_app
    with TestClient(create_app(FakeEngine(), tmp_path), base_url="http://localhost") as c:
        for path in ("/", "/theme.js", "/app.js"):
            res = c.get(path)
            assert res.headers["cache-control"] == "no-cache"
            assert c.get(path, headers={"If-None-Match": res.headers["etag"]}).status_code == 304


def test_without_voices_the_library_still_works(tmp_path):
    class Silent(FakeEngine):
        def voices(self): return []
    c = TestClient(create_app(Silent(), tmp_path), base_url="http://localhost", headers={"X-Reader": "1"})
    id = c.post("/api/docs/text", json={"title": "", "text": "Hello there."}).json()["id"]
    assert c.get("/api/voices").json() == [] and c.get(f"/api/docs/{id}").status_code == 200
    assert c.get(f"/api/docs/{id}/audio/0?voice=q_alistair").status_code == 404

def test_every_voice_has_its_transcript():
    """Without one, a voice drifts out of its accent."""
    import json
    from pathlib import Path
    qwen = Path(__file__).parent.parent / "qwen"
    voices = json.loads((qwen / "voices.json").read_text())
    assert len(voices) == 26 and all(len(v["text"]) > 60 and (qwen / "voices" / v["file"]).exists() for v in voices)

def test_rename(ctx):
    _, c = ctx
    id = c.post("/api/docs/text", json={"title": "Old", "text": "Some words."}).json()["id"]
    put = lambda title, id=id: c.put(f"/api/docs/{id}/title", json={"title": title})
    assert put("  A  new\nname ").json() == {"title": "A new name"}
    assert c.get(f"/api/docs/{id}").json()["title"] == "A new name"
    assert put("  ").status_code == 400 and put("x" * 301).status_code == 422 and put("X", "gone").status_code == 404
    assert c.get("/api/docs").json()[0]["title"] == "A new name"
