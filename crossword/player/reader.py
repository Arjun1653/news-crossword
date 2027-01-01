"""Project a day's news before extracting a reader's limited recall."""
from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

from ..contracts import LIMITS


@dataclass(frozen=True, slots=True)
class Headline:
    id: int
    title: str


@dataclass(frozen=True, slots=True)
class FullStory(Headline):
    body: str


@dataclass(frozen=True, slots=True)
class Fact:
    source: int
    sentence: int  # zero identifies a headline
    terms: tuple[str, ...]
    names: tuple[str, ...]
    pairs: tuple[tuple[str, str], ...]
    tags: tuple[str, ...]
    participants: tuple[tuple[str, str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Memory:
    persona: str
    facts: tuple[Fact, ...]


STOP = frozenset("""the an and that they have from this which after first his her while who how all
there these its such their for was were are off has had our will with when she said would
year years more than about but before also into being what other over some now under
during been one two out three only any them says not did again those where day times
can may still should would could your then both most just you like about here very through
than around much whose why where whom besides formerly among another name given either
alongside following according amid""".split())
WORD = re.compile(r"[^\W\d_]+")
JUNK = re.compile(r"^(?:photograph|picture|credit|image|sign up|subscribe|read more|https?://|#)"
                  r"|\b(?:newsletter|photograph:|video credit|image credit)\b", re.I)
HEADLINE_LIMIT, SENTENCE_LIMIT = 5, 8


def view(pool, persona):
    """Trusted boundary. Only the permitted projection participates in sorting."""
    if persona not in LIMITS:
        raise ValueError("unknown reader")
    topic = persona.removesuffix("_fan")
    visible = [(a.title, a.body if a.topic == topic else None) for a in pool]
    visible.sort(key=lambda item: (item[0], item[1] is not None, item[1] or ""))
    return tuple(Headline(i, title) if body is None else FullStory(i, title, body)
                 for i, (title, body) in enumerate(visible, 1))


def fold(token):
    # Split punctuation before accent folding, so a possessive is never
    # mistaken for a different name. Do not guess a missing letter.
    letters = "".join(c for c in unicodedata.normalize("NFKD", token)
                      if not unicodedata.combining(c))
    return letters.lower() if letters.isascii() and letters.isalpha() else ""


def keywords(text):
    return tuple(w for m in WORD.finditer(text)
                 if len(w := fold(m.group())) >= 3 and w not in STOP)


def tags(line):
    """Scores, ranks, dates and short acronyms can be cues but never answers."""
    values = re.findall(r"\b\d+[-–]\d+\b|\b\d+(?:\.\d+)?(?:[mb]n?)?%?|\b[A-Z]{2}\b", line)
    return tuple(sorted({v.lower().replace("–", "-") for v in values[:4]}))


# Only retain a role when the permitted text connects it to a name.
# A participant can be familiar without the reader remembering who scored.
ROLES = {
    "sport": frozenset("striker forward player substitute winger midfielder defender "
                       "goalkeeper captain bowler batter scorer teammate".split()),
    "arts": frozenset("actor actress singer director artist musician dancer performer "
                      "star producer writer".split()),
    "public": frozenset("minister governor senator mayor president chancellor executive "
                        "chair candidate".split()),
}
ACTIONS = {"scores": "scorer", "scored": "scorer", "netted": "scorer",
           "directed": "director", "sang": "singer", "starred": "actor"}


def participants(line, pairs):
    """A bounded note of who took part. Never query another story for a name."""
    if not pairs:
        return ()
    words = [fold(m.group()) for m in WORD.finditer(line)]
    found = set()
    for i in range(len(words)-1):
        pair = words[i], words[i+1]
        if pair not in pairs:
            continue
        before = words[i-1] if i else ""
        if any(before in roles for roles in ROLES.values()):
            found.add((*pair, before))
        if i+2 < len(words) and words[i+2] in ACTIONS:
            found.add((*pair, ACTIONS[words[i+2]]))
    return tuple(sorted(found))


def recall(line, source, index, frequency):
    """Keep unordered salient terms and adjacent capitalised pairs, not raw sentences."""
    names, pairs, words = set(), set(), {}
    previous = None
    for match in WORD.finditer(line):
        raw = match.group()
        w = fold(raw)
        if (len(w) < 3 or w in STOP or
                (match.start() and line[match.start()-1].isdigit()) or
                (match.end() < len(line) and line[match.end()].isdigit())):
            previous = None
            continue
        words.setdefault(w, len(words))
        if raw[0].isupper():
            names.add(w)
            if previous and line[previous[1]:match.start()].isspace():
                pairs.add((previous[0], w))
            previous = w, match.end()
        else:
            previous = None
    if not words:
        return None
    linked = {w for pair in pairs for w in pair}
    capacity = HEADLINE_LIMIT if index == 0 else SENTENCE_LIMIT
    # Headline salience is independent of every article body, even for a fan.
    order = sorted(words, key=lambda w: (w not in linked, w not in names,
                                         -frequency[w] if index else 0, words[w]))
    kept = set(order[:capacity])
    retained = tuple(sorted((a, b) for a, b in pairs if a in kept and b in kept))
    return Fact(source, index, tuple(sorted(kept)), tuple(sorted(names & kept)),
                retained, tags(line), participants(line, retained))


def read(stories):
    """The extractor accepts only projected records. It never sees a puzzle."""
    facts = []
    for story in stories:
        if type(story) not in (Headline, FullStory):
            raise TypeError("expected projected news")
        lines = [story.title]
        if type(story) is FullStory:
            for paragraph in story.body.splitlines():
                if paragraph.strip() and not JUNK.search(paragraph.strip()):
                    lines.extend(re.split(r"(?<=[.!?])\s+", paragraph.strip()))
        frequency = Counter(keywords(" ".join(lines)))
        for index, line in enumerate(lines):
            fact = recall(line, story.id, index, frequency)
            if fact is not None:
                facts.append(fact)
    return tuple(facts)


def remember(pool, persona):
    return Memory(persona, read(view(pool, persona)))
