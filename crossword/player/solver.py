"""Deterministic decisions from one reader's memory and confirmed squares."""
import re
from types import MappingProxyType

from .reader import Memory, fold, keywords, tags
from .vocabulary import DEFINITIONS, SYNONYMS

THRESHOLD = .35
PASSAGES = 5
GENERIC = frozenset("report news story team player club game movie review star work former new "
                    "year part league win match day world number record performer artist".split())
NAME = re.compile(r"\b(surname|last name|family name|first name|given name|forename)\b", re.I)


def concepts(words):
    return frozenset(SYNONYMS.get(w, w) for w in words)


GLOSSES = MappingProxyType({word: concepts(keywords(definition))
                            for word, definition in DEFINITIONS.items()})


def confidence(first, second):
    return .75 * first + .25 * (first - second)


def compatible(word, pattern):
    return len(word) == len(pattern) and all(x == "." or x == y for x, y in zip(pattern, word))


def name_request(clue):
    """Keep the named person separate from the event or people in parentheses."""
    primary = clue.partition("(")[0].strip()
    who = re.match(r"^([A-Z][^\W\d_]+) who\b", primary)
    if who:
        return "surname", fold(who[1])
    relation = NAME.search(primary)
    if not relation:
        return None, None
    kind = "surname" if relation[1].lower() in {"surname", "last name", "family name"} else "given"
    owner = re.search(r"([A-Z][^\W\d_]+)[’']s\s*$", primary[:relation.start()])
    if owner:
        return kind, fold(owner[1])
    after = primary[relation.end():]
    target = re.match(r"\s+of\s+(?:[a-z-]+\s+){0,3}([A-Z][^\W\d_]+)\b", after)
    return kind, fold(target[1]) if target else None


def associations(fact, relation, target, overlap, raw):
    """Require an exact link when a clue supplies one half of a name."""
    if not relation:
        return {}
    links = {}
    for a, b in fact.pairs:
        known, answer = (a, b) if relation == "surname" else (b, a)
        if target and known == target:
            links[answer] = (a, b)
    if target or len(overlap) < 3:
        return links
    roles = {"star", "actor", "director", "coach", "captain", "governor", "singer"}
    possible = [(a, b) for a, b in fact.pairs if a not in raw and b not in raw]
    if len(possible) == 1 and overlap & roles:
        a, b = possible[0]
        links[b if relation == "surname" else a] = (a, b)
    return links


def candidates_for(clue, pattern, memory, rejected=()):
    """Search up to five relevant notes. Keep a reason when there is no guess."""
    if not re.fullmatch(r"[.A-Z]{3,9}", pattern):
        raise ValueError("invalid visible pattern")
    if "." not in pattern:
        # An exact transcription of confirmed squares requires no news knowledge.
        if pattern in rejected:
            return [], "already rejected"
        return [dict(word=pattern, score=1., source="crossings", cues=[], fit=1.,
                     support=1., visible=1.)], "all letters confirmed"

    facts = memory.facts if isinstance(memory, Memory) else memory
    raw = frozenset(keywords(clue))
    query = concepts(raw) | set(tags(clue))
    named_cues = {fold(w) for w in re.findall(r"\b[A-Z][^\W\d_]{2,}\b", clue.partition(" ")[2])}
    named_cues = (named_cues & raw) - GENERIC
    visible = 1 - pattern.count(".") / len(pattern)
    relation, target = name_request(clue)
    if target:
        named_cues = {target}
    opening = next(iter(keywords(clue)), "")
    sense = SYNONYMS.get(opening, opening)
    # Definitions headed by a known common noun call for the right kind of
    # answer. A person's name in the same article is not a kind of agreement.
    ordinary = {w for w, gloss in GLOSSES.items() if len(w) == len(pattern)
                and (sense in gloss or sense == w.lower())}
    guesses = {}
    retrieval = []
    blocked = set()

    def allowed(word):
        term = word.lower()
        if (word in rejected or term in raw
                or (term in SYNONYMS and SYNONYMS[term] in raw and not relation)):
            return False
        return compatible(word, pattern)

    def offer(word, cues, strength, source, sentence=None, link=None):
        fit = len(cues) / max(1, len(query))
        score = .5 * fit + .3 * strength + .2 * visible
        if word not in guesses or score > guesses[word]["score"]:
            guesses[word] = dict(word=word, score=score, source=source, sentence=sentence,
                                 cues=sorted(cues), fit=fit, support=strength, visible=visible,
                                 association=link)

    for fact in facts:
        overlap = query & (concepts(fact.terms) | set(fact.tags))
        if not overlap:
            continue
        if named_cues and not named_cues.intersection(fact.names):
            blocked.add("unrelated story")
            continue
        links = associations(fact, relation, target, overlap, raw)
        if relation and not links:
            blocked.add("unverified name association")
            continue
        if not any(allowed(w.upper()) for w in (links or fact.terms)):
            blocked.add("no compatible recalled word")
            continue
        # Never use raw article order or private metadata to break a tie.
        rank = (-len(overlap), -len(overlap - GENERIC), fact.sentence != 0,
                fact.source, fact.sentence)
        retrieval.append((rank, fact, overlap, links))

    for _, fact, overlap, links in sorted(retrieval, key=lambda row: row[0])[:PASSAGES]:
        for term in fact.terms:
            word = term.upper()
            if not allowed(word):
                continue
            if relation and term not in links:
                continue
            gloss = GLOSSES.get(word, frozenset())
            semantic = query & gloss if not links else frozenset()
            if ordinary and not links and word not in ordinary and not semantic:
                blocked.add("incompatible sense")
                continue
            # A generic word in the same article does not support an entity.
            # Require independent cues, an explicit name link or a lexical sense.
            if not (links or semantic - GENERIC or (len(overlap) >= 2 and overlap - GENERIC)):
                blocked.add("weak context")
                continue
            if term not in fact.names and not gloss:
                blocked.add("incidental prose")
                continue
            offer(word, overlap | semantic, 1., fact.source, fact.sentence, links.get(term))

    if not relation:
        for word, gloss in GLOSSES.items():
            if not allowed(word):
                continue
            shared = query & gloss
            if shared and (len(shared) >= 2 or shared - GENERIC):
                offer(word, shared, .5, "vocabulary")

    choices = sorted(guesses.values(), key=lambda item: (-item["score"], item["word"]))
    return choices, ", ".join(sorted(blocked)) or "no supporting recall"


def certainty(choices):
    first, second = ([x["score"] for x in choices[:2]] + [0, 0])[:2]
    return confidence(first, second)


def suggest(clue, pattern, memory, rejected=()):
    choices, _ = candidates_for(clue, pattern, memory, rejected)
    return certainty(choices), choices


def choose(board, memory, history):
    """Scan free of charge. Only the winning move is sent to the referee."""
    moves = []
    solved = {m["guess"] for past in history.values() for m in past if m["correct"]}
    for slot in board.slots:
        pattern = "".join(board.grid[y][x] for y, x in slot.cells())
        past = history.get(slot.id, ())
        if past and (past[-1]["correct"] or len(past) >= 2 or pattern == past[-1]["pattern"]):
            continue
        choices, reason = candidates_for(slot.clue, pattern, memory, solved | {x["guess"] for x in past})
        conf = certainty(choices)
        guess = choices[0]["word"] if conf >= THRESHOLD else ""
        if choices:
            reason = ("below confidence threshold" if not guess else
                      "all letters confirmed" if "." not in pattern else
                      "new crossing" if past else "best supported guess")
        moves.append(dict(word=slot.id, guess=guess, pattern=pattern, confidence=conf,
                          reason=reason, candidates=choices[:PASSAGES]))
    if not moves:
        return None
    moves.sort(key=lambda m: (-m["confidence"], int(m["word"][:-1]), m["word"][-1]))
    best = moves[0]
    best["deferred"] = [dict(word=m["word"], confidence=m["confidence"],
                             reason="lower priority" if m["guess"] else m["reason"])
                        for m in moves[1:]]
    return best
