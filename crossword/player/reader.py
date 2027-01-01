"""Filter first, then build temporary memories using visible words only."""
from dataclasses import dataclass
from collections import Counter
import re

from ..clues import ascii_text, tokens
from ..contracts import LIMITS


@dataclass(frozen=True)
class Headline:
    id: int
    title: str


@dataclass(frozen=True)
class FullStory(Headline):
    body: str


@dataclass(frozen=True)
class Fact:
    source: int
    terms: tuple[str, ...]


STOP = set("""the an and that they have from this which after first his her while who how all
there these its such their for was were are off has had our will with when she said would
year years more than about but with before also into being what other over some now under
during been one two out three only any them says not did again those this where day times
can may still should would could your then both most just you like about here very through
than around much""".split())


def view(pool, persona):
    if persona not in LIMITS:
        raise ValueError("unknown reader")
    interest = persona.removesuffix("_fan")
    return tuple(FullStory(i, a.title, a.body) if a.topic == interest else Headline(i, a.title)
                 for i, a in enumerate(pool))


def keywords(text):
    return tuple(w for w in tokens(text) if len(w) >= 3 and w not in STOP)


def read(stories):
    """Retain salient terms, without exact sentences or word order."""
    result = []
    for story in stories:
        lines = [story.title]
        if isinstance(story, FullStory):
            lines.extend(re.split(r"(?<=[.!?])\s+|\n", story.body))
        frequencies = Counter(keywords(" ".join(lines)))
        for n, line in enumerate(lines):
            names = set(re.findall(r"\b[A-Z][a-z]{2,}\b", ascii_text(line)))
            names = {word.lower() for word in names}
            terms = list(dict.fromkeys(keywords(line)))
            # Favour names and recurring terms. Preserve source order only for ties.
            terms.sort(key=lambda w: (w in names, frequencies[w], len(w)), reverse=True)
            if terms:
                result.append(Fact(story.id, tuple(sorted(terms[:5 if n == 0 else 8]))))
    return tuple(result)
