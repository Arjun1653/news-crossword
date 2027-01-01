"""Deterministic decisions from one reader's memory and confirmed squares."""
import re
from types import MappingProxyType

from .reader import ACTIONS, ROLES, Memory, fold, keywords, tags
from .strategy import pencil, select
from .vocabulary import DEFINITIONS, SYNONYMS

PASSAGES = 5
GENERIC = frozenset("report news story team player club game movie review star work former new "
                    "year part league win match day world number record performer artist".split())
CALENDAR = frozenset("""january february march april may june july august september october
november december monday tuesday wednesday thursday friday saturday sunday""".split())
EVENT_WORDS = GENERIC | {"cup", "final", "tournament", "festival", "election",
                         "ceremony", "scored", "scores", "scorer", "award", "prize"}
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
    target = re.match(r"\s+of\s+(?:(?!(?:in|of|for|at|from|on)\b)[a-z-]+\s+){0,3}"
                      r"([A-Z][^\W\d_]+)\b", after)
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


def role_request(raw, relation, target):
    if target:
        return frozenset()
    if not relation and not (raw & ({"scorer", "striker", "bowler", "goalkeeper",
                                    "director", "minister", "governor", "mayor"} | ACTIONS.keys())):
        return frozenset()
    return frozenset(ACTIONS.get(w, w) for w in raw
                     if w in ACTIONS or any(w in group for group in ROLES.values()))


def related_people(fact, roles, relation, raw):
    """Only names with a visible participation cue in the same field qualify."""
    candidates = {}
    for first, last, role in fact.participants:
        if first in raw or last in raw:
            continue
        if not any(role in group and roles & group for group in ROLES.values()):
            continue
        term = first if relation == "given" else last
        exact = role in roles
        if term not in candidates or exact:
            candidates[term] = ((first, last), role, exact)
    return candidates


def candidates_for(clue, pattern, memory, rejected=()):
    """Search up to five relevant notes. Keep a reason when there is no guess."""
    if not re.fullmatch(r"[.A-Z]{3,9}", pattern):
        raise ValueError("invalid visible pattern")
    if "." not in pattern:
        # An exact transcription of confirmed squares requires no news knowledge.
        if pattern in rejected:
            return [], "already rejected"
        return [dict(word=pattern, score=1., source="crossings", cues=[], fit=1.,
                     support=1., visible=1., recall="confirmed")], "all letters confirmed"

    facts = memory.facts if isinstance(memory, Memory) else memory
    raw = frozenset(keywords(clue))
    query = concepts(raw) | set(tags(clue))
    named_cues = {fold(w) for w in re.findall(r"\b[A-Z][^\W\d_]{2,}\b", clue.partition(" ")[2])}
    named_cues = (named_cues & raw) - GENERIC
    visible = 1 - pattern.count(".") / len(pattern)
    relation, target = name_request(clue)
    roles = role_request(raw, relation, target)
    asks_person = bool(roles and (relation or re.match(r"^who\b", clue, re.I)))
    headlines = {f.source: f for f in facts if not f.sentence} if roles else {}
    if target:
        named_cues = {target}
    opening = next(iter(keywords(clue)), "")
    sense = SYNONYMS.get(opening, opening)
    # Definitions headed by a known common noun call for the right kind of
    # answer. A person's name in the same article is not a kind of agreement.
    ordinary = {w for w, gloss in GLOSSES.items() if len(w) == len(pattern)
                and (sense in gloss or sense == w.lower())}
    temporal = raw & {"month", "weekday", "calendar", "date", "season"}
    guesses = {}
    retrieval = []
    blocked = set()

    def allowed(word):
        term = word.lower()
        if term in CALENDAR and not (relation or temporal):
            return False
        if (word in rejected or term in raw
                or (term in SYNONYMS and SYNONYMS[term] in raw and not relation)):
            return False
        return compatible(word, pattern)

    def offer(word, cues, strength, source, sentence=None, link=None, *,
              recall="vocabulary", role=None, bridge=()):
        fit = len(cues) / max(1, len(query))
        score = .5 * fit + .3 * strength + .2 * visible
        if word not in guesses or score > guesses[word]["score"]:
            guesses[word] = dict(word=word, score=score, source=source, sentence=sentence,
                                 cues=sorted(cues), fit=fit, support=strength, visible=visible,
                                 association=link, recall=recall, role=role,
                                 headline_cues=sorted(bridge))

    for fact in facts:
        overlap = query & (concepts(fact.terms) | set(fact.tags))
        people = related_people(fact, roles, relation, raw) if roles else {}
        bridge = set()
        header = headlines.get(fact.source)
        if people and fact.sentence and header:
            bridge = (query & (concepts(header.terms) | set(header.tags))) - overlap
        cues = overlap | bridge
        if not cues:
            continue
        names = set(fact.names)
        if bridge:
            names.update(header.names)
        if named_cues and not named_cues.intersection(names):
            blocked.add("unrelated story")
            continue
        # A bridge must anchor a specific event, not just a shared profession.
        if roles:
            anchors = named_cues - EVENT_WORDS - roles
            context = cues - EVENT_WORDS - roles
            if anchors and not anchors.intersection(names):
                blocked.add("different event")
                continue
            if people and not anchors and len(context) < 2:
                blocked.add("no distinctive event")
                continue
        links = associations(fact, relation, target, overlap, raw)
        if people:
            links = {w: entry[0] for w, entry in people.items()}
        if (relation or asks_person) and not links:
            blocked.add("unverified name association")
            continue
        if not any(allowed(w.upper()) for w in (links or fact.terms)):
            blocked.add("no compatible recalled word")
            continue
        # Never use raw article order or private metadata to break a tie.
        rank = (-len(cues), -len(cues - GENERIC), fact.sentence != 0,
                fact.source, fact.sentence)
        retrieval.append((rank, fact, cues, links, people, bridge))

    used = set()
    for _, fact, overlap, links, people, bridge in sorted(retrieval, key=lambda row: row[0]):
        notes = {(fact.source, fact.sentence)}
        if bridge:
            notes.add((fact.source, 0))
        if len(used | notes) > PASSAGES:
            continue
        used.update(notes)
        for term in fact.terms:
            word = term.upper()
            if not allowed(word):
                continue
            if (relation or people) and term not in links:
                continue
            if term in people:
                pair, role, exact = people[term]
                kind = "explicit" if fact.sentence else "headline"
                strength = 1. if fact.sentence else .8
                if not exact:
                    kind, strength = "associated", .45
                offer(word, overlap, strength, fact.source, fact.sentence, pair,
                      recall=kind, role=role, bridge=bridge)
                continue
            gloss = GLOSSES.get(word, frozenset())
            semantic = query & gloss if not links else frozenset()
            if ordinary and not links and word not in ordinary and len(semantic) < 2:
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
            kind = "explicit" if fact.sentence else "headline"
            offer(word, overlap | semantic, 1. if fact.sentence else .8,
                  fact.source, fact.sentence, links.get(term), recall=kind)

    if not relation and not asks_person:
        for word, gloss in GLOSSES.items():
            if not allowed(word):
                continue
            shared = query & gloss
            if ordinary and word not in ordinary and len(shared) < 2:
                continue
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
    moves = {}
    solved = {m["guess"] for past in history.values() for m in past if m["correct"]}
    for slot in board.slots:
        pattern = "".join(board.grid[y][x] for y, x in slot.cells())
        past = history.get(slot.id, ())
        if past and (past[-1]["correct"] or len(past) >= 2 or pattern == past[-1]["pattern"]):
            continue
        choices, reason = candidates_for(slot.clue, pattern, memory, solved | {x["guess"] for x in past})
        conf = certainty(choices)
        guess = choices[0]["word"] if choices else ""
        if choices:
            reason = ("all letters confirmed" if "." not in pattern else
                      "new crossing" if past else "best supported guess")
        recall = choices[0]["recall"] if choices else "none"
        moves[slot.id] = dict(word=slot.id, guess=guess, recall=recall, pattern=pattern, confidence=conf,
                              reason=reason, candidates=choices[:PASSAGES], pencil=pencil(choices))
    return select(board, moves)
