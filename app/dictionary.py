"""Definitions from the dictionaries built into macOS. Works offline, and nothing leaves the Mac."""
import ctypes
import re
import threading
from ctypes import c_char_p, c_long, c_uint32, c_void_p

_UTF8 = 0x08000100
_lock = threading.Lock()
_SECTIONS = r"(?:PHRASES|PHRASAL VERBS|DERIVATIVES|ORIGIN|USAGE|WORD TRENDS)"


class _Range(ctypes.Structure):
    _fields_ = [("location", c_long), ("length", c_long)]


def _load():
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    cs = ctypes.CDLL("/System/Library/Frameworks/CoreServices.framework/CoreServices")
    cf.CFStringCreateWithCString.restype = c_void_p
    cf.CFStringCreateWithCString.argtypes = [c_void_p, c_char_p, c_uint32]
    cf.CFStringGetLength.restype = c_long
    cf.CFStringGetLength.argtypes = [c_void_p]
    cf.CFStringGetCString.argtypes = [c_void_p, c_char_p, c_long, c_uint32]
    cf.CFRelease.argtypes = [c_void_p]
    cs.DCSCopyTextDefinition.restype = c_void_p
    cs.DCSCopyTextDefinition.argtypes = [c_void_p, c_void_p, _Range]
    return cf, cs


def _ask_mac(word: str) -> str:
    with _lock:
        cf, cs = _load()
        asked = cf.CFStringCreateWithCString(None, word.encode(), _UTF8)
        if not asked:
            return ""
        found = cs.DCSCopyTextDefinition(None, asked, _Range(0, cf.CFStringGetLength(asked)))
        cf.CFRelease(asked)
        if not found:
            return ""
        room = cf.CFStringGetLength(found) * 4 + 1
        buffer = ctypes.create_string_buffer(room)
        cf.CFStringGetCString(found, buffer, room, _UTF8)
        cf.CFRelease(found)
        return buffer.value.decode(errors="replace").strip()


def layout(entry: str) -> dict:
    """The Mac gives an entry as one long line. This finds the word, how it's said, and where each meaning starts."""
    head, bar, rest = entry.partition(" | ")
    said, more, body = rest.partition(" | ")
    if not bar or not more or len(head) > 80:
        return {"word": "", "said": "", "lines": [{"kind": "text", "text": entry}]}
    head, extra, _ = re.split(r"( (?:noun|verb|adjective|adverb|preposition|\()\b| \()", head + " (", maxsplit=1)
    if extra != " (" or " (" in entry[:len(head) + 2]:  # said differently in each tense, so that's part of the text
        said, body = "", entry[len(head):].strip()
    plain = head.split()
    half = len(plain) // 2
    word = " ".join(plain[:half]) if half and "".join(plain[half:]).replace("·", "") == "".join(plain[:half]) else head.replace("·", "")
    lines, begin, kind, number = [], 0, "text", 1

    def add(end):
        if text := body[begin:end].strip():
            lines.append({"kind": kind, "text": text})

    for m in re.finditer(rf"(?<!\S)(?:(•) |(\d+) (?=[\[(a-zA-Z])|({_SECTIONS})(?= ))", body):
        if m[2]:
            # Numbers inside a meaning ("the year 2 BC") aren't the start of one.
            if int(m[2]) not in (number, 1) or not re.search(r"(?:^|[.)\]|:]|noun|verb|adjective|adverb|preposition|determiner|exclamation|conjunction|pronoun) $", body[:m.start()]):
                continue
            number = int(m[2]) + 1
        add(m.start())
        if m[3]:
            lines.append({"kind": "section", "text": m[3].capitalize()})
        kind, begin = ("more", m.end()) if m[1] else ("meaning", m.start()) if m[2] else ("text", m.end())
    add(len(body))
    return {"word": word, "said": said.strip(), "lines": lines}


def define(word: str) -> dict | None:
    """The entry for a word or short phrase, in whichever dictionaries are turned on in the Mac's Dictionary app."""
    word = re.sub(r"\s+", " ", word.replace("’", "'")).strip()
    try:
        entry = _ask_mac(word) or (_ask_mac(word[:-2]) if word.endswith("'s") else "")
    except (OSError, AttributeError):  # not a Mac
        return None
    return layout(entry) if entry else None
