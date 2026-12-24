import threading, time, wave
import numpy as np
import pytest
from app.export import file_name
from tests.test_server import FakeEngine, ctx

def wait(c):
    for _ in range(200):
        s = c.get("/api/export").json()
        if s["state"] != "working": return s
        time.sleep(.05)
    raise AssertionError("never finished")

def test_export_makes_one_playable_file(ctx, tmp_path):
    e, c = ctx
    id = c.post("/api/docs/text", json={"title": "A/B: Book", "text": "The first sentence is long enough to stand alone. The second sentence is long enough as well.\n\nThe third one starts a new paragraph."}).json()["id"]
    assert c.post(f"/api/docs/{id}/chapters/0/export?voice=v", headers={"X-Reader": ""}).status_code == 403
    assert c.post(f"/api/docs/{id}/chapters/9/export?voice=v").status_code == 404
    c.get(f"/api/docs/{id}/audio/0?voice=v")
    assert c.post(f"/api/docs/{id}/chapters/0/export?voice=v").json()["total"] == 3
    s = wait(c)
    assert s["state"] == "done" and s["done"] == 3 and s["name"] == "A B Book.m4a"
    assert e.calls == ["The first sentence is long enough to stand alone.", "The second sentence is long enough as well.",
                       "The third one starts a new paragraph."]  # in order, and nothing made twice
    r = c.get(f"/api/export/{s['id']}")
    assert r.status_code == 200 and r.content[4:8] == b"ftyp" and "A%20B%20Book.m4a" in r.headers["content-disposition"]
    import subprocess
    (tmp_path / "x.m4a").write_bytes(r.content)
    subprocess.run(["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI16", tmp_path / "x.m4a", tmp_path / "x.wav"], check=True)
    w = wave.open(str(tmp_path / "x.wav"))
    assert w.getnframes() / w.getframerate() == pytest.approx(3 * .1 + .25 + .6 + .6, abs=.1)
    assert not list((tmp_path / "export").glob("*.wav"))
    assert c.get("/api/export/other").status_code == 404

def test_export_can_be_cancelled_and_fail(ctx, tmp_path):
    e, c = ctx
    go, real = threading.Event(), e.synthesize
    e.synthesize = lambda *a: (go.wait(5), real(*a))[1]
    id = c.post("/api/docs/text", json={"text": "The first sentence is long enough to stand alone. The second sentence is long enough as well."}).json()["id"]
    url = f"/api/docs/{id}/chapters/0/export?voice=v"
    assert c.post(url).status_code == 200
    assert c.post(url).status_code == 409
    assert c.delete("/api/export").json() == {"state": "idle"}
    go.set()
    time.sleep(.3)
    assert len(e.calls) == 1 and c.get("/api/export").json() == {"state": "idle"}
    assert not list((tmp_path / "export").iterdir())
    def broken(*a): raise RuntimeError("no")
    e.synthesize = broken
    c.post(url)
    assert wait(c)["state"] == "failed"
    e.synthesize = real
    c.post(url)
    assert wait(c)["state"] == "done"

def test_file_names():
    assert file_name("../a: b?\n") == "a b.m4a" and file_name("...") == "Chapter.m4a"
    assert file_name("Pensées") == "Pensées.m4a" and file_name("So on,…") == "So on,.m4a" and len(file_name("x" * 500)) < 130

def test_export_and_read_part_of_a_chapter(ctx):
    e, c = ctx
    text = "The first sentence is long enough to stand alone. The second sentence is long enough as well. The third one is the last."
    id = c.post("/api/docs/text", json={"title": "Book", "text": text}).json()["id"]
    url = f"/api/docs/{id}/chapters/0/export?voice=v"
    assert c.post(url + "&first=0&begin=4&last=1&end=19").json()["part"] is True
    s = wait(c)
    assert s["state"] == "done" and s["total"] == 2 and s["name"] == "Book - first sentence is long enough to stand alone.m4a"
    assert e.calls == ["first sentence is long enough to stand alone.", "The second sentence"]
    assert c.get(f"/api/docs/{id}/audio/1?voice=v&end=19").status_code == 200 and len(e.calls) == 2  # already made
    c.get(f"/api/docs/{id}/audio/2?voice=v&begin=0&end=999")
    c.get(f"/api/docs/{id}/audio/2?voice=v")
    assert e.calls[2:] == ["The third one is the last."]  # all of a sentence is the same as the sentence
    assert c.post(url + "&first=7&last=9").status_code == 400
    assert c.post(url + "&first=0&begin=48&last=0").status_code == 400  # only a full stop

def test_dictionary(ctx):
    from app.dictionary import layout
    found = layout("grace grās | ɡrās |") ; assert found["lines"]
    found = layout("rejoice re·joice | rəˈjois | verb 1 [no object] feel joy: in 2 places. • show it. 2 cause joy. ORIGIN Middle English.")
    assert (found["word"], found["said"]) == ("rejoice", "rəˈjois")
    assert [(x["kind"], x["text"]) for x in found["lines"]] == [
        ("text", "verb"), ("meaning", "1 [no object] feel joy: in 2 places."), ("more", "show it."), ("meaning", "2 cause joy."),
        ("section", "Origin"), ("text", "Middle English.")]
    _, c = ctx
    assert c.get("/api/define", params={"word": "rejoiced"}).json()["word"] == "rejoice"
    assert c.get("/api/define", params={"word": "zzxq"}).status_code == 404 and c.get("/api/define?word=").status_code == 422
