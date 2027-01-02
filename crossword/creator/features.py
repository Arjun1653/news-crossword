"""Deterministic tags from the same creator fields available on checkpoint replay."""
import re
from itertools import product
from typing import NamedTuple

from .clues import CAP, terms
from .definitions import SENSES


class Features(NamedTuple):
    group: str
    answer_type: str | None
    cue: str | None


def kind(entry):
    """The narrower original categories used for layout diversity and rivals."""
    return _kind(entry.clue)


def _kind(clue):
    clue = clue.lower()
    if "surname" in clue:
        return "surname"
    if "first name" in clue or "given name" in clue:
        return "given"
    if clue.startswith(("film ranked", "film reviewed", "word before", "word after")):
        return "work"
    return None


def clue_family(clue):
    if clue.startswith(("Film ranked", "Film reviewed", "Word before", "Word after",
                        "Series with", "Film series", "Subtitle of")):
        return "work"
    if re.match(rf"{CAP}(?: who (?:directed|plays|moved)|, (?:star|subject) of )", clue):
        return "surname"
    if family := _kind(clue):
        return family
    if (clue.startswith(("Winner of", "Host of", "Side ", "Team beaten", "Runner-up",
                         "Destination for", "New manager at", "New coach at", "Company ",
                         "Economy where", "Location of", "Owner of"))
            or re.search(r" winner of the | new club in | targeted by ", clue)):
        return "entity"


def answer_type(entry):
    if family := clue_family(entry.clue):
        return family
    if entry.answer.lower() in SENSES:
        return "ordinary"
    return None


# Priority is part of the learning rule. Match the creator's relation templates,
# not arbitrary capitalized words, bare numbers, ages, scores or release years.
_ROLE = (r"writer-director|director|filmmaker|actor|actress|manager|coach|captain|"
         r"goalkeeper|striker|midfielder|governor|singer|rapper|chief executive|"
         r"chair|chancellor|minister|defender|substitute|CEO")
_CUES = (
    ("amount", r"[$£€₹]\s*\d|\b\d+(?:\.\d+)?\s*(?:%|million\b|billion\b|per cent\b)"),
    ("person", rf"^(?:Surname|First name|Given name) of (?:(?:{_ROLE}) )?{CAP}\b"
               rf"|^{CAP}(?:['’]s (?:first name|given name|surname|new club)"
               rf"| who (?:directed|plays|moved)|, (?:star|subject) of)"
               rf"|^Job {CAP} takes at |^Destination for {CAP} {CAP}|\(given name {CAP}\)"
               rf"|\bstarring {CAP}\b|\b(?:title decider|final) featuring {CAP}\b"
               rf"|{CAP} {CAP} biopic\b"
               rf"|^Starring part for {CAP} {CAP}|\bto {CAP} {CAP}['’]s "
               rf"|^Title decider that {CAP} {CAP} left\b"),
    ("team", rf"^(?:New (?:manager|coach) at |Side that (?:beat|defeated) |"
             rf"(?:Team|Side) beaten (?:\S+ )?by ){CAP}\b"),
    ("event", rf"^(?:Winner of the |Host of the |Runner-up in the |\S+ winner of the )"
              rf"|\b{CAP} (?:Cup|Open|Festival|Championships?|Games|final)\b"),
    ("place", rf"\b(?:near |factory in |shops in |till in |growth in |slowed in |"
              rf"operator in |vehicles in (?:the )?){CAP}\b"),
    ("role", rf"(?i:\b(?:{_ROLE})\b)"),
)


# Reject unsupported dimensions when loading counts, even if a total reconciles.
_MATCH = ("own", "other")
_EXPOSURE = ("headline", "detail")
_FAMILY = ("ordinary", "given", "surname", "work", "entity")
WARNING_PATTERNS = {"/".join(p) for p in product(
    ("direct", "indirect"), (*_FAMILY, "unknown"), (*dict(_CUES), "unknown"))}
# Length is pooled within type and exposure. Compare clue anchors only with
# public headline words, without access to the reader's recall or guesses.
_LENGTHS = ("short", "medium", "long")
_CONTEXT = ("bare", "single", "multiple", "contested")
KEYS = {
    "lengths": {"/".join(t) for t in product(_EXPOSURE, _FAMILY, _LENGTHS)},
    "contexts": {"/".join(t) for t in product(_MATCH, _EXPOSURE, _CONTEXT)},
    "groups": {"/".join(g) for g in product(_MATCH, _EXPOSURE, ("direct", "indirect"))},
    "types": {"/".join(t) for t in product(_EXPOSURE, _FAMILY)},
    "cues": {f"{i}/{cue}" for i in _MATCH for cue, _ in _CUES},
}


def primary_cue(clue):
    return next((name for name, pattern in _CUES if re.search(pattern, clue)), None)


def warning_pattern(entry):
    return "/".join((entry.style, answer_type(entry) or "unknown",
                     primary_cue(entry.clue) or "unknown"))


def features(entry, persona):
    if entry.style not in ("direct", "indirect"):
        raise ValueError("unknown clue style")
    interest = "own" if entry.article.topic == persona.removesuffix("_fan") else "other"
    exposure = "headline" if entry.answer in terms(entry.article.title) else "detail"
    family = answer_type(entry)
    cue = primary_cue(entry.clue)
    return Features(f"{interest}/{exposure}/{entry.style}",
                    f"{exposure}/{family}" if family else None,
                    f"{interest}/{cue}" if cue else None)


class Evidence(NamedTuple):
    group: str
    answer_type: str | None
    cue: str | None
    length: str | None
    context: str


def identifiers(clue):
    """Count named or numerical anchors, excluding template words."""
    return {token.upper() for token in re.findall(r"\b[A-Z][a-z]+\b|\b[0-9]+(?:[.][0-9]+)?", clue)
            if token not in {"Winner", "Host", "Given", "First", "Name", "Surname", "Film", "Side",
                             "Team", "New", "Destination", "Word", "The", "Who", "Director", "No"}}


def evidence(entry, persona, contested=False):
    tags = features(entry, persona)
    size = len(entry.answer)
    bucket = "short" if size <= 4 else "medium" if size <= 6 else "long"
    length = f"{tags.answer_type}/{bucket}" if tags.answer_type else None
    anchors = identifiers(entry.clue)
    supported = anchors.intersection(re.findall(r"[A-Z]+|[0-9]+(?:[.][0-9]+)?", entry.article.title.upper()))
    detail = "contested" if contested else _CONTEXT[min(2, len(supported))]
    context = tags.group.rsplit("/", 1)[0] + "/" + detail
    return Evidence(*tags, length, context)
