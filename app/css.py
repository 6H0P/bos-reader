"""Just enough CSS to tell how the text of an EPUB looks: italics, boldness, size, alignment and indents."""
import re
from typing import NamedTuple

_ITALIC_TAGS = {"i", "em", "cite", "dfn", "var", "address"}
_BOLD_TAGS = {"b", "strong", "th", "h1", "h2", "h3", "h4", "h5", "h6"}
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_COMPOUND = re.compile(r"([\w-]+|\*)?((?:[.#][\w-]+)*)")
_SIZES = {"xx-small": .6, "x-small": .75, "small": .89, "medium": 1, "large": 1.2, "x-large": 1.5, "xx-large": 2}
_LINE = 30  # a line of text is about this many ems wide, which gives percentages a size


class Look(NamedTuple):
    italic: bool = False
    bold: bool = False
    size: float = 1  # 1 is the reader's usual size
    align: str = ""
    left: float = 0  # space beside the text, in ems, adding up everything it's inside
    right: float = 0
    indent: float = 0  # of the first line; less than 0 when the other lines are indented instead


def _length(value) -> float | None:
    m = re.fullmatch(r"([-+]?(?:\d+\.?\d*|\.\d+))(em|rem|ex|px|pt|%)?", value)
    if not m or (not m[2] and float(m[1])):
        return None
    return float(m[1]) * {"ex": .5, "px": 1 / 16, "pt": 1 / 12, "%": _LINE / 100}.get(m[2], 1)


def _declared(text) -> dict:
    """What some declarations say about the look. A size is a pair: the number, and whether it multiplies the one around it."""
    out = {}
    for prop, value in re.findall(r"([\w-]+)\s*:\s*([^;]+)", text.lower()):
        value = value.replace("!important", "").strip()
        if value.startswith("inherit"):
            continue
        words = value.split()
        if prop == "font":
            out["italic"] = bool(re.search(r"\b(italic|oblique)\b", value))
            out["bold"] = bool(re.search(r"\b(bold|bolder|[6-9]00)\b", value))
        elif prop == "font-style" and re.match(r"italic|oblique|normal", value):
            out["italic"] = not value.startswith("normal")
        elif prop == "font-weight" and re.match(r"bold|normal|lighter|[1-9]00", value):
            out["bold"] = bool(re.match(r"bold|[6-9]00", value))
        elif prop == "font-size":
            if value in _SIZES:
                out["size"] = (_SIZES[value], False)
            elif value in ("smaller", "larger"):
                out["size"] = (.83 if value == "smaller" else 1.2, True)
            elif value.endswith("%") and _length(value) is not None:
                out["size"] = (_length(value) / _LINE, True)
            elif _length(value):
                out["size"] = (_length(value), value.endswith("em") and not value.endswith("rem"))
        elif prop == "text-align" and value in ("left", "right", "center", "justify", "start", "end"):
            out["align"] = value
        elif prop == "text-indent":
            out["indent"] = _length(value) or 0
        elif prop in ("margin", "padding") and 1 <= len(words) <= 4:
            out[prop + "-right"] = _length(words[1 if len(words) > 1 else 0]) or 0
            out[prop + "-left"] = _length(words[(0, 1, 1, 3)[len(words) - 1]]) or 0
        elif prop in ("margin-left", "margin-right", "padding-left", "padding-right"):
            out[prop] = _length(value) or 0
    return out


def _compound(text):
    m = _COMPOUND.fullmatch(text)
    if not m:
        return None
    names = re.findall(r"([.#])([\w-]+)", m[2])
    return ((m[1] or "*").lower(), {n for k, n in names if k == "."}, {n for k, n in names if k == "#"})


def _fits(el, compound) -> bool:
    tag, classes, ids = compound
    return isinstance(el.tag, str) and tag in ("*", el.tag.lower()) \
        and classes <= set(el.get("class", "").split()) and ids <= {el.get("id")}


class Looks:
    """Rules from a book's style sheets. Selectors with anything unusual in them are ignored."""

    def __init__(self, sheets):
        self.rules = {}  # filed under a class, id or tag that the element must have
        order = 0
        for sheet in sheets:
            sheet = re.sub(r"/\*.*?\*/|<!--|-->|@(?:import|charset|namespace)[^;{]*;", "", sheet, flags=re.S)
            for selectors, declarations in _RULE.findall(sheet):
                declared = _declared(declarations)
                if not declared or "@" in selectors:
                    continue
                for selector in selectors.split(","):
                    path = [_compound(part) for part in selector.replace(">", " > ").split() if part != ">"]
                    if path and None not in path:
                        weight = (sum(len(i) for _, _, i in path), sum(len(c) for _, c, _ in path),
                                  sum(t != "*" for t, _, _ in path))
                        tag, classes, ids = path[-1]
                        key = "#" + min(ids) if ids else "." + min(classes) if classes else tag
                        order += 1
                        self.rules.setdefault(key, []).append((weight, order, path, declared))

    def of(self, el, outer: Look, block: bool) -> Look:
        """How an element's text looks, given how the text around it does."""
        tag = el.tag if isinstance(el.tag, str) else ""
        fitting = []
        for key in {"*", tag.lower(), "#" + el.get("id", ""), *("." + c for c in el.get("class", "").split())}:
            fitting += [r for r in self.rules.get(key, ()) if _fits(el, r[2][-1]) and self._inside(el, r[2][:-1])]
        said = {}
        for *_, declared in sorted(fitting, key=lambda r: r[:2]):  # the last to say something wins
            said.update(declared)
        if el.get("style"):
            said.update(_declared(el.get("style")))
        size, relative = said.get("size", ({"small": .83, "big": 1.2}.get(tag, 1), True))
        align = said.get("align", "center" if tag == "center" else el.get("align", "").lower() if block else "")
        beside = [said.get("margin" + side, 0) + said.get("padding" + side, 0) if block else 0 for side in ("-left", "-right")]
        return Look(said.get("italic", outer.italic or tag in _ITALIC_TAGS), said.get("bold", outer.bold or tag in _BOLD_TAGS),
                    size * outer.size if relative else size, align or outer.align,
                    outer.left + beside[0], outer.right + beside[1], said.get("indent", outer.indent))

    @staticmethod
    def _inside(el, path) -> bool:
        path = list(path)
        for parent in el.iterancestors():
            if not path:
                break
            if _fits(parent, path[-1]):
                path.pop()
        return not path
