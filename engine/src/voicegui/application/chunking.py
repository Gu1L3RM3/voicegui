"""Splits a text into short chunks for synthesis and sets the pause after each one.

Preferred cut points, in order: sentence, clause, word and, only as a last resort, the middle of a word.
Abbreviations, numbers, money amounts and web addresses are never split.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import IntEnum

MAX_CHUNK_CHARS = 230  # CJK characters count as 2: each carries much more speech
_MAX_GLUED_CHARS = 40

PARAGRAPH_PAUSE_S = 0.7
SENTENCE_PAUSE_S = 0.35
CLAUSE_PAUSE_S = 0.2


class Boundary(IntEnum):
    WORD = 0
    CLAUSE = 1
    SENTENCE = 2


_PAUSES = {Boundary.WORD: 0.0, Boundary.CLAUSE: CLAUSE_PAUSE_S, Boundary.SENTENCE: SENTENCE_PAUSE_S}


@dataclass(frozen=True)
class Chunk:
    text: str
    pause_after_s: float


@dataclass(frozen=True)
class _Atom:
    """A piece that must not be cut (one word, or several that go together)."""

    text: str
    spaced: bool  # there was a space before it in the original text
    boundary: Boundary = Boundary.WORD


_CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]")
_CJK_SPLIT = re.compile(r"[^。！？｡．，、；：､]*[。！？｡．，、；：､]+[」』”’）】》]*|[^。！？｡．，、；：､]+")
_CLOSERS = "\"'”’»)]}」』）】》"
_OPENERS = "\"'“‘«([{「『（【《¿¡"
_SENTENCE_END = tuple(".!?…。！？｡．")
_CLAUSE_END = tuple(",;:，、；：､")
_DASHES = {"-", "–", "—"}
_CURRENCY = re.compile(r"^(?:[A-Z]{0,3}\$|€|£|¥)$")
_URL = re.compile(r"(?i)(?:[a-z][a-z0-9+.-]*://|www\.|\S@\S+\.\w|\w\.(?:com|br|org|net|io|gov|edu)\b)")
_DOTTED = re.compile(r"^(?:[^\W\d_]\.){2,}$")  # e.g., i.e., S.A., a.C.
_LIST_NUMBER = re.compile(r"^\d{1,3}\.$")
_ABBREVIATIONS = frozenset(
    ["adv", "aprox", "arq", "art", "av", "cap", "cel", "cf", "cia", "dep", "des", "dr", "dra", "drs", "ed", "eng", "etc", "ex", "exa", "exma", "exmo", "fig", "gen", "gov", "ilma", "ilmo", "inc", "jr", "ltda", "min", "mr", "mrs", "mt", "núm", "num", "nº", "obs", "pág", "págs", "pç", "pça", "pp", "pres", "prof", "profa", "profs", "ref", "séc", "sen", "sgt", "sr", "sra", "sras", "srs", "srta", "st", "sta", "sto", "tel", "vol", "vs"]
)


def _weight(text: str) -> int:
    return len(text) + len(_CJK.findall(text))


def _is_abbreviation(token: str) -> bool:
    core = token.lstrip(_OPENERS)
    if not core.endswith(".") or core.endswith(".."):
        return False
    stem = core[:-1]
    initial = len(stem) == 1 and stem.isalpha() and (stem.isupper() or stem in "pnr")
    return initial or bool(_DOTTED.match(core)) or stem.lower() in _ABBREVIATIONS


def _boundary(token: str, following: str | None) -> Boundary:
    if token in _DASHES:
        return Boundary.CLAUSE
    core = token.rstrip(_CLOSERS)
    if core.endswith(_CLAUSE_END):
        return Boundary.CLAUSE
    if not core.endswith(_SENTENCE_END) or _is_abbreviation(core):
        return Boundary.WORD
    if following and following.lstrip(_OPENERS)[:1].islower():
        # continues the same sentence ("approx. two", '"Really?" she said')
        return Boundary.WORD if core.endswith(".") and not core.endswith("..") else Boundary.CLAUSE
    return Boundary.SENTENCE


def _tokens(paragraph: str) -> list[tuple[str, bool]]:
    """(word, had a space before). CJK text is also split at punctuation."""
    out: list[tuple[str, bool]] = []
    for word in paragraph.split():
        for index, piece in enumerate(_CJK_SPLIT.findall(word)):
            out.append((piece, index == 0))
    return out


def _atoms(paragraph: str) -> list[_Atom]:
    atoms: list[_Atom] = []
    tokens = _tokens(paragraph)
    held: tuple[str, bool] | None = None  # abbreviation or currency waiting for the next word
    for index, (token, spaced) in enumerate(tokens):
        following = tokens[index + 1][0] if index + 1 < len(tokens) else None
        starts_sentence = not atoms or atoms[-1].boundary == Boundary.SENTENCE
        sticks = following is not None and (held is None or len(held[0]) < _MAX_GLUED_CHARS) and (
            _is_abbreviation(token)
            or bool(_CURRENCY.match(token.lstrip(_OPENERS)))
            or (held is None and starts_sentence and bool(_LIST_NUMBER.match(token)))
        )
        if held:
            token, spaced = held[0] + (" " if spaced else "") + token, held[1]
            held = None
        if sticks:
            held = (token, spaced)
            continue
        atoms.append(_Atom(token, spaced, _boundary(tokens[index][0], following)))
    return atoms


def _join(atoms: Iterable[_Atom]) -> str:
    return "".join((" " if a.spaced and i else "") + a.text for i, a in enumerate(atoms))


def _groups(atoms: list[_Atom], level: Boundary) -> list[list[_Atom]]:
    """Groups the atoms that end at a boundary of level `level` or stronger."""
    groups: list[list[_Atom]] = [[]]
    for atom in atoms:
        groups[-1].append(atom)
        if atom.boundary >= level:
            groups.append([])
    return [g for g in groups if g]


def _cut(atom: _Atom, limit: int) -> list[list[_Atom]]:
    """Splits a giant word; web addresses stay whole."""
    if _URL.search(atom.text):
        return [[atom]]
    pieces: list[str] = [""]
    for char in atom.text:
        if pieces[-1] and _weight(pieces[-1] + char) > limit:
            pieces.append("")
        pieces[-1] += char
    last = len(pieces) - 1
    return [
        [_Atom(p, atom.spaced if i == 0 else False, atom.boundary if i == last else Boundary.WORD)]
        for i, p in enumerate(pieces)
    ]


def _pack(atoms: list[_Atom], limit: int, level: Boundary = Boundary.SENTENCE) -> list[list[_Atom]]:
    packed: list[list[_Atom]] = []
    current: list[_Atom] = []
    for group in _groups(atoms, level):
        if _weight(_join(current + group)) <= limit:
            current += group
            continue
        if current:
            packed.append(current)
            current = []
        if _weight(_join(group)) <= limit:
            current = group
        elif level > Boundary.WORD:
            packed += _pack(group, limit, Boundary(level - 1))
        else:
            packed += _cut(group[0], limit)
    if current:
        packed.append(current)
    return packed


def _paragraphs(text: str) -> list[str]:
    """A blank line separates paragraphs; a single line break only separates if the line ended the sentence."""
    paragraphs: list[str] = []
    open_paragraph = False
    for line in text.splitlines():
        line = line.strip()
        if not line:
            open_paragraph = False
            continue
        words = line.split()
        if open_paragraph:
            last = paragraphs[-1].split()[-1]
            if _boundary(last, words[0]) < Boundary.SENTENCE:
                paragraphs[-1] += " " + line
                continue
        paragraphs.append(line)
        open_paragraph = True
    return paragraphs


def chunk_text(text: str, limit: int = MAX_CHUNK_CHARS) -> list[Chunk]:
    """Chunks in reading order. Chunks with nothing pronounceable are dropped."""
    chunks: list[Chunk] = []
    for paragraph in _paragraphs(text):
        packed = _pack(_atoms(paragraph), limit)
        for index, atoms in enumerate(packed):
            end = index == len(packed) - 1
            pause = PARAGRAPH_PAUSE_S if end else _PAUSES[atoms[-1].boundary]
            content = _join(atoms)
            if any(c.isalnum() for c in content):
                chunks.append(Chunk(content, pause))
            elif chunks:
                chunks[-1] = replace(chunks[-1], pause_after_s=max(chunks[-1].pause_after_s, pause))
    if chunks:
        chunks[-1] = replace(chunks[-1], pause_after_s=0.0)
    return chunks
