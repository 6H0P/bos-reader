"""Documents and reading positions, in one SQLite file."""
import sqlite3
import time
import uuid
from contextlib import contextmanager

from .text import sentences

_SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
  id TEXT PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL,
  created REAL NOT NULL, opened REAL NOT NULL, position INTEGER NOT NULL DEFAULT 0,
  sentences INTEGER NOT NULL, chars INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS chapters(
  doc TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE, idx INTEGER NOT NULL,
  title TEXT NOT NULL, first INTEGER NOT NULL, count INTEGER NOT NULL,
  chars_before INTEGER NOT NULL, PRIMARY KEY(doc, idx));
CREATE TABLE IF NOT EXISTS sentences(
  doc TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE, idx INTEGER NOT NULL,
  para INTEGER NOT NULL, ends_para INTEGER NOT NULL, text TEXT NOT NULL,
  PRIMARY KEY(doc, idx)) WITHOUT ROWID;
-- In a table of its own so that versions from before collections can still open the library.
CREATE TABLE IF NOT EXISTS collections(
  doc TEXT PRIMARY KEY REFERENCES docs(id) ON DELETE CASCADE, name TEXT NOT NULL COLLATE NOCASE);
-- Paragraphs that aren't plain text: 'title', 'heading' or 'quote'. Separate for the same reason.
CREATE TABLE IF NOT EXISTS styles(
  doc TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE, para INTEGER NOT NULL,
  style TEXT NOT NULL, PRIMARY KEY(doc, para)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS pronunciations(
  word TEXT PRIMARY KEY COLLATE NOCASE, say TEXT NOT NULL);
"""

# Added the first time the list is created. Each has the phonetic form that earlier versions
# stored, which is swapped for the plain spelling if it's still there unchanged.
_STARTER_WORDS = [
    ("Fyodor", "Fyoh-dor", "/fj\u02c8o\u028ad\u0254\u02d0\u0279/"),
    ("Dostoyevsky", "Dostuh-yefskee", "/d\u02cc\u0251\u02d0st\u0259j\u02c8\u025bfski/"),
    ("Dostoevsky", "Dostuh-yefskee", "/d\u02cc\u0251\u02d0st\u0259j\u02c8\u025bfski/"),
    ("Blaise Pascal", "Blez Pass-kal", "/bl\u02c8\u025bz p\u00e6sk\u02c8\u00e6l/"),
    ("Blase Pascal", "Blez Pass-kal", "/bl\u02c8\u025bz p\u00e6sk\u02c8\u00e6l/"),
    ("Pascal", "Pass-kal", "/p\u00e6sk\u02c8\u00e6l/"),
]

_DOCS = "SELECT docs.*, COALESCE(collections.name, '') AS collection FROM docs LEFT JOIN collections ON collections.doc=docs.id "


class Library:
    def __init__(self, path):
        self.path = path
        with self._db() as db:
            new = not db.execute("SELECT 1 FROM sqlite_master WHERE name='pronunciations'").fetchone()
            db.executescript(_SCHEMA)
            if new:
                db.executemany("INSERT INTO pronunciations VALUES(?,?)", [w[:2] for w in _STARTER_WORDS])
            db.executemany("UPDATE pronunciations SET say=? WHERE word=? AND say=?",
                           [(say, word, old) for word, say, old in _STARTER_WORDS])

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def add(self, title, author, chapters, styles=()) -> str:
        """`styles` has one entry for each paragraph of the whole document, empty for plain text."""
        doc, now = uuid.uuid4().hex, time.time()
        chapter_rows, rows, para_no, chars = [], [], 0, 0
        for c, (name, paras) in enumerate(chapters):
            first, before = len(rows), chars
            for p in paras:
                parts = sentences(p)
                for i, s in enumerate(parts):
                    rows.append((doc, len(rows), para_no, i == len(parts) - 1, s))
                    chars += len(s)
                para_no += 1
            chapter_rows.append((doc, c, name, first, len(rows) - first, before))
        if not rows:
            raise ValueError("There's no text to read.")
        with self._db() as db:
            db.execute("INSERT INTO docs VALUES(?,?,?,?,?,0,?,?)",
                       (doc, title, author, now, now, len(rows), chars))
            db.executemany("INSERT INTO chapters VALUES(?,?,?,?,?,?)", chapter_rows)
            db.executemany("INSERT INTO sentences VALUES(?,?,?,?,?)", rows)
            db.executemany("INSERT INTO styles VALUES(?,?,?)", [(doc, n, s) for n, s in enumerate(styles) if s])
        return doc

    def list(self):
        with self._db() as db:
            return [dict(r) for r in db.execute(_DOCS + "ORDER BY opened DESC")]

    def get(self, doc):
        with self._db() as db:
            row = db.execute(_DOCS + "WHERE id=?", (doc,)).fetchone()
            if row is None:
                return None
            db.execute("UPDATE docs SET opened=? WHERE id=?", (time.time(), doc))
            chapters = db.execute("SELECT idx,title,first,count,chars_before FROM chapters "
                                  "WHERE doc=? ORDER BY idx", (doc,)).fetchall()
            return {**dict(row), "chapters": [dict(c) for c in chapters]}

    def chapter(self, doc, idx):
        with self._db() as db:
            return [dict(r) for r in db.execute(
                "SELECT s.idx, s.para, s.ends_para, s.text, COALESCE(y.style, '') AS style "
                "FROM sentences s JOIN chapters c ON c.doc=s.doc "
                "LEFT JOIN styles y ON y.doc=s.doc AND y.para=s.para "
                "WHERE s.doc=? AND c.idx=? AND s.idx>=c.first AND s.idx<c.first+c.count "
                "ORDER BY s.idx", (doc, idx))]

    def sentence(self, doc, idx):
        with self._db() as db:
            r = db.execute("SELECT text, ends_para FROM sentences WHERE doc=? AND idx=?",
                           (doc, idx)).fetchone()
            return dict(r) if r else None

    def set_title(self, doc, title):
        with self._db() as db:
            return db.execute("UPDATE docs SET title=? WHERE id=?", (title, doc)).rowcount > 0

    def set_position(self, doc, idx) -> bool:
        with self._db() as db:
            return db.execute("UPDATE docs SET position=? WHERE id=? AND ?>=0 AND ?<sentences",
                              (idx, doc, idx, idx)).rowcount > 0

    def set_collection(self, doc, name) -> str | None:
        """Puts a document in a collection, or takes it out if the name is empty. Returns the name as stored."""
        with self._db() as db:
            if not db.execute("SELECT 1 FROM docs WHERE id=?", (doc,)).fetchone():
                return None
            if not name:
                db.execute("DELETE FROM collections WHERE doc=?", (doc,))
                return ""
            # "history" joins an existing "History" instead of starting a second one.
            same = db.execute("SELECT name FROM collections WHERE name=? AND doc<>?", (name, doc)).fetchone()
            name = same["name"] if same else name
            db.execute("INSERT INTO collections VALUES(?,?) ON CONFLICT(doc) DO UPDATE SET name=excluded.name", (doc, name))
            return name

    def delete(self, doc) -> bool:
        with self._db() as db:
            return db.execute("DELETE FROM docs WHERE id=?", (doc,)).rowcount > 0

    def pronunciations(self):
        with self._db() as db:
            return [dict(r) for r in db.execute("SELECT word, say FROM pronunciations ORDER BY word")]

    def set_pronunciation(self, word, say):
        with self._db() as db:
            db.execute("INSERT INTO pronunciations VALUES(?,?) "
                       "ON CONFLICT(word) DO UPDATE SET word=excluded.word, say=excluded.say", (word, say))

    def delete_pronunciation(self, word) -> bool:
        with self._db() as db:
            return db.execute("DELETE FROM pronunciations WHERE word=?", (word,)).rowcount > 0
