import asyncio
import os
import socket
import threading
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import epub, pdf
from .dictionary import define
from .engine import QwenEngine
from .export import Export, file_name
from .library import Library
from .model_download import ModelDownload
from .speech import HEADING, PARAGRAPH, PLAIN, Speech
from .text import clean, for_speech, is_symbol, plain_chapters, spoken as speakable, subheads

ROOT = Path(__file__).resolve().parent.parent
MAX_UPLOAD = 100 * 1024 * 1024
SAMPLE = "The rain had not let up since morning. \"You came back,\" she said, and set the lantern down."


class PasteIn(BaseModel):
    title: str = Field("", max_length=300)
    text: str = Field(max_length=20_000_000)


class PositionIn(BaseModel):
    position: int


class TitleIn(BaseModel):
    title: str = Field(max_length=300)


class CollectionIn(BaseModel):
    name: str = Field(max_length=60)


class PronunciationIn(BaseModel):
    word: str = Field(max_length=100)
    say: str = Field(max_length=200)


def from_our_page(x_reader: str | None = Header(None)):
    """Other websites can't send this header, so they can't change the library."""
    if x_reader != "1":
        raise HTTPException(403, "Request didn't come from the reader page.")


class FreshFiles(StaticFiles):
    """The page checks for new files every time, so an updated app never runs with parts of the old one."""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(engine, data_dir: Path, download=None) -> FastAPI:
    data_dir.mkdir(parents=True, exist_ok=True)
    library = Library(data_dir / "library.db")
    speech = Speech(engine, data_dir / "audio")
    export = Export(speech, data_dir / "export")
    queue = asyncio.Lock()
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    guard = [Depends(from_our_page)]

    def entries_for_speech():
        entries = library.pronunciations()
        respell = getattr(engine, "respell", None)
        return [{**e, "say": respell(e["say"])} for e in entries] if respell else entries

    def check_voice(voice):
        if voice not in {v["id"] for v in engine.voices()}:
            raise HTTPException(404, "Unknown voice.")

    def to_say(s, entries):
        """What to read for a sentence, with a line for each subhead in it, and what it's the end of."""
        said = [speakable(part, entries) for part in subheads(s["text"], s["marks"])]
        ends = PLAIN if not s["ends_para"] else HEADING if s["style"] in ("title", "heading") else PARAGRAPH
        return "\n".join(x for x in said if x), ends

    def cut(s, begin=0, end=None):
        """The part of a sentence between two characters."""
        size = len(s["text"])
        begin, end = max(0, begin), size if end is None else min(end, size)
        if begin == 0 and end == size:
            return s
        marks = [[max(a, begin) - begin, min(b, end) - begin, kind] for a, b, kind in s["marks"]
                 if (a < end and b > begin if kind == "i" else begin < a < end)]
        return {**s, "text": s["text"][begin:end], "marks": marks, "ends_para": s["ends_para"] and end == size}

    async def clip(request, spoken, voice, ends):
        path = speech.cached(spoken, voice, ends)
        if path is None:
            async with queue:
                # Skip work the page gave up on, e.g. after jumping elsewhere.
                if await request.is_disconnected():
                    return Response(status_code=499)
                path = await run_in_threadpool(speech.get, spoken, voice, ends)
        return FileResponse(path, media_type="audio/wav",
                            headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/download")
    def download_status():
        return download.status() if download else {"state": "unavailable"}

    @app.post("/api/download/{action}", dependencies=guard)
    def download_action(action: Literal["start", "pause"]):
        if not download:
            raise HTTPException(404, "There's nothing to download.")
        getattr(download, action)()
        return download.status()

    @app.get("/api/voices")
    def voices():
        return engine.voices()

    @app.get("/api/voices/{voice}/sample")
    async def sample(voice: str, request: Request):
        await run_in_threadpool(check_voice, voice)
        return await clip(request, SAMPLE, voice, False)

    @app.get("/api/docs")
    def docs():
        return library.list()

    @app.post("/api/docs/text", dependencies=guard)
    def add_text(body: PasteIn):
        chapters = plain_chapters(body.text)
        if not chapters:
            raise HTTPException(400, "There's no text to read.")
        first = chapters[0][1][0]
        title = clean(body.title) or (first if len(first) <= 60 else first[:57].rsplit(" ", 1)[0] + "…")
        return {"id": library.add(title, "", chapters)}

    @app.post("/api/docs/file", dependencies=guard)
    def add_file(file: UploadFile):
        name = Path(file.filename or "").name
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "That file is over the 100 MB limit.")
        try:
            if name.lower().endswith(".epub"):
                book = epub.parse(data)
                return {"id": library.add(book["title"], book["author"], book["chapters"], book["styles"], book["marks"])}
            if name.lower().endswith(".pdf"):
                book = pdf.parse(data, name)
                return {"id": library.add(book["title"], book["author"], book["chapters"])}
            if name.lower().endswith((".txt", ".md")):
                try:
                    text = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = data.decode("cp1252", "replace")
                return {"id": library.add(Path(name).stem, "", plain_chapters(text))}
        except ValueError as e:
            raise HTTPException(400, str(e))
        raise HTTPException(415, "Only EPUB, PDF and plain text files work so far.")

    @app.get("/api/docs/{doc}")
    def get_doc(doc: str):
        found = library.get(doc)
        if not found:
            raise HTTPException(404, "That document no longer exists.")
        return found

    @app.get("/api/docs/{doc}/chapters/{idx}")
    def get_chapter(doc: str, idx: int):
        return library.chapter(doc, idx)

    @app.put("/api/docs/{doc}/position", dependencies=guard)
    def set_position(doc: str, body: PositionIn):
        if not library.set_position(doc, body.position):
            raise HTTPException(404, "No such place in that document.")
        return {"ok": True}

    @app.put("/api/docs/{doc}/title", dependencies=guard)
    def set_title(doc: str, body: TitleIn):
        title = clean(body.title)
        if not title:
            raise HTTPException(400, "The title can't be empty.")
        if not library.set_title(doc, title):
            raise HTTPException(404, "That document no longer exists.")
        return {"title": title}

    @app.put("/api/docs/{doc}/collection", dependencies=guard)
    def set_collection(doc: str, body: CollectionIn):
        name = library.set_collection(doc, clean(body.name))
        if name is None:
            raise HTTPException(404, "That document no longer exists.")
        return {"collection": name}

    @app.delete("/api/docs/{doc}", dependencies=guard)
    def delete_doc(doc: str):
        if not library.delete(doc):
            raise HTTPException(404, "That document no longer exists.")
        return {"ok": True}

    @app.get("/api/docs/{doc}/audio/{idx}")
    async def audio(doc: str, idx: int, voice: str, request: Request, prepare: bool = False,
                    begin: int = 0, end: int | None = None):
        await run_in_threadpool(check_voice, voice)
        s = await run_in_threadpool(library.sentence, doc, idx)
        if not s:
            raise HTTPException(404, "No such sentence.")
        entries = await run_in_threadpool(entries_for_speech)
        spoken, ends = to_say(cut(s, begin, end), entries)
        done = await clip(request, spoken, voice, ends)
        return Response(status_code=204) if prepare and done.status_code == 200 else done

    @app.get("/api/docs/{doc}/chapters/{idx}/ready")
    def ready(doc: str, idx: int, voice: str):
        """Which sentences of a chapter already have audio in this voice."""
        check_voice(voice)
        entries = entries_for_speech()
        said = [(s["idx"], *to_say(s, entries)) for s in library.chapter(doc, idx)]
        return [i for i, spoken, ends in said if speech.ready(spoken, voice, ends)]

    @app.post("/api/docs/{doc}/chapters/{idx}/export", dependencies=guard)
    def start_export(doc: str, idx: int, voice: str, first: int | None = None, begin: int = 0,
                     last: int | None = None, end: int | None = None):
        """Exports a chapter, or only from one place to another: `begin` is a character of the sentence `first`, `end` of `last`."""
        check_voice(voice)
        lines, found = library.chapter(doc, idx), library.get(doc)
        if not lines:
            raise HTTPException(404, "That chapter no longer exists.")
        part = first is not None or last is not None
        if part:
            first, last = lines[0]["idx"] if first is None else first, lines[-1]["idx"] if last is None else last
            lines = [cut(s, begin if s["idx"] == first else 0, end if s["idx"] == last else None)
                     for s in lines if first <= s["idx"] <= last]
        entries = entries_for_speech()
        clips = [to_say(s, entries) for s in lines]
        if part and not any(spoken for spoken, _ in clips):
            raise HTTPException(400, "There's nothing to read in that selection.")
        title = found["title"]
        if part:
            words = " ".join(s["text"] for s in lines).split()
            title = f"{title[:60]} - {' '.join(words[:8])}"
        elif len(found["chapters"]) > 1:
            title = f"{title[:80]} - {found['chapters'][idx]['title']}"
        if not export.start(clips, voice, file_name(title), doc=doc, chapter=idx, part=part):
            raise HTTPException(409, "Something else is still being exported.")
        return export.status()

    @app.get("/api/export")
    def export_status():
        return export.status()

    @app.delete("/api/export", dependencies=guard)
    def cancel_export():
        export.cancel()
        return export.status()

    @app.get("/api/export/{id}")
    def export_file(id: str):
        found = export.file(id)
        if not found:
            raise HTTPException(404, "That file is no longer here. Export it again.")
        return FileResponse(found[0], media_type="audio/mp4", filename=found[1])

    @app.get("/api/define")
    def definition(word: str = Query(min_length=1, max_length=100)):
        found = define(clean(word))
        if not found:
            raise HTTPException(404, f"“{clean(word)}” isn't in your Mac's dictionary.")
        return found

    @app.get("/api/pronunciations")
    def pronunciations():
        return library.pronunciations()

    @app.put("/api/pronunciations", dependencies=guard)
    def set_pronunciation(body: PronunciationIn):
        word, say = clean(body.word), clean(body.say)
        if not word or not for_speech(say):
            raise HTTPException(400, "Fill in both the word and how to say it.")
        if not for_speech(word) and not is_symbol(word):
            raise HTTPException(400, "Punctuation can't be given a pronunciation.")
        library.set_pronunciation(word, say)
        return {"ok": True}

    @app.delete("/api/pronunciations", dependencies=guard)
    def delete_pronunciation(word: str):
        if not library.delete_pronunciation(word):
            raise HTTPException(404, "That word is no longer on the list.")
        return {"ok": True}

    @app.get("/api/pronunciations/preview")
    async def preview(voice: str, request: Request, word: str = Query(max_length=100),
                      say: str = Query(max_length=200)):
        await run_in_threadpool(check_voice, voice)
        word, say = clean(word), clean(say)
        if say and hasattr(engine, "respell"):
            say = engine.respell(say)
        entries = [{"word": word, "say": say}] if say else []
        return await clip(request, speakable(word, entries), voice, PLAIN)

    app.mount("/", FreshFiles(directory=ROOT / "app" / "static", html=True))
    return app


def quit_with_parent():
    """The Mac app holds our stdin open. When it goes away, for any reason, so do we."""
    while os.read(0, 1024):
        pass
    os._exit(0)


def listen(port, fall_back):
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        if not fall_back:
            raise SystemExit(f"Port {port} is already in use.")
        sock.bind(("127.0.0.1", 0))
    return sock


def main():
    import uvicorn
    in_app = os.environ.get("READER_IN_APP") == "1"
    path = lambda name, default: Path(os.environ.get(name) or default)
    model = ModelDownload(ROOT / "qwen/model.json", path("READER_QWEN_MODEL", ROOT / "models/qwen"))
    qwen = QwenEngine(ROOT / "qwen", model, path("READER_QWEN_PYTHON", ROOT / "qwen/.venv/bin/python"),
                      os.environ.get("READER_QWEN_PACKAGES"))
    app = create_app(qwen, path("READER_DATA", ROOT / "data"), model if qwen.supported else None)
    sock = listen(int(os.environ.get("PORT", 8765)), in_app)
    if in_app:
        threading.Thread(target=quit_with_parent, daemon=True).start()
    print(f"Reader is at http://localhost:{sock.getsockname()[1]}", flush=True)
    uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[sock])


if __name__ == "__main__":
    main()
