"""Construct short clues from attested relations, titles and word senses."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from ..clues import ascii_text, leaks, tokens
from ..contracts import Candidate
from .definitions import SENSES
from .phrases import render

CAP = r"[A-ZÀ-ÖØ-Þ][^\W\d_]*"
NAME = rf"{CAP}(?: (?:of the |of |the |del |de )?{CAP}){{0,3}}"
IGNORE = set("""a an the and this that how his her as at it also after but by from into in of
on only one two for why with its has can some we i he she who new more no they best just when
before will under all are you first last out is if our disused revealed fans other police
various european football time now me half hurry failing total dangerous about
neutrality nothing there be my""".split())
ORGANISATIONS = set("""united city palace women town county rovers athletic albion wanderers
league cup champions real bayern bank water motors airways office house street financial
services stock exchange school university fc royal group mountain national capital media""".split())
BAD = re.compile(r"(?i)\b(?:video|newsletter|photograph|trailer for|read more|sign up|"
                 r"click here|subscribe|share this|image credit|https?)\b|[#<>@_]|\.{3}|…")


def word(raw):
    """Accents may fold. Never turn punctuation or an unsupported letter into a shorter word."""
    if not all(ch.isalpha() and len(ascii_text(ch)) == 1 for ch in raw):
        return ""
    return ascii_text(raw).upper()


def terms(text):
    """Keep possessives separate and compounds intact before folding accents."""
    return {word(m.group()) for m in re.finditer(r"(?<![\w-])[^\W\d_]{3,9}(?![\w-])", text)}


def anchors(title, answer):
    """Find compact, intact news identifiers, keeping multiword names together."""
    title = re.sub(r"^‘.+?’\s*[:–—]\s*|:\s*‘.+$|^Half of |^The (?=[A-Z])", "", title)
    title = re.sub(r"(?i)^(?:the )?\d+ best albums of (\d+): No \d+ [–—-] ([^:]+):.*", r"\2", title)
    found = []
    for m in re.finditer(rf"\b{NAME}\b", title):
        cue = m.group()
        if cue.lower() in IGNORE or leaks(ascii_text(answer), cue) or len(cue) < 2:
            continue
        if cue.split()[0].lower() in IGNORE and len(cue.split()) > 1:
            cue = cue.split(" ", 1)[1]
        if cue.startswith(("of ", "the ")) or cue.endswith(" No"):
            continue
        if (cue.lower() in IGNORE or cue.lower() in SENSES or len(cue) < 2
                or cue in found or title[m.end():].startswith("-")):
            continue
        found.append(cue)
    return found


@dataclass(frozen=True)
class CueEdit:
    """One optional span and the identifying details that must survive it."""
    kind: str
    value: str
    fragment: str
    retained: tuple[str, ...]

    def shorten(self, clue):
        if clue.count(self.fragment) != 1 or self.value not in self.fragment:
            raise ValueError("invalid_cue_span")
        short = clue.replace(self.fragment, "", 1).strip()
        if not short or not self.retained or not all(x in short for x in self.retained):
            raise ValueError("missing_identifier")
        return short[:1].upper() + short[1:]


def senses(article):
    title = article.title
    for term in dict.fromkeys(tokens(title)):
        sense = SENSES.get(term)
        if not sense or not re.search(sense.context, title, re.I):
            continue
        if not re.search(rf"(?<![\w-]){term}(?![\w-])", title, re.I):
            continue
        cues = anchors(title, term)
        if not cues:
            continue
        direct = render(term, title, cues, sense.definition)
        indirect = None
        if (len(cues[0]) > 3 and len(cues) == 2 and cues[0] not in {"Christmas", "Great Britain"}
                and direct.endswith(f"({cues[0]}, {cues[1]})")):
            indirect = CueEdit("context", cues[1], f", {cues[1]}", (cues[0],))
        if term == "final" and len(cues) == 2 and direct.endswith(f" left in the {cues[1]}"):
            indirect = CueEdit("event", cues[1], f" in the {cues[1]}", (cues[0],))
        if direct.startswith(sense.definition) and len(cues) == 1 and len(cues[0]) <= 2:
            continue
        yield term, direct, indirect, title


def events(article):
    """Only transform complete matched relations. Avoid inferring winners from a mention."""
    t = article.title
    if "?" in t or re.search(r"\b(?:if|unless|denies|could|might|would|rumour|reportedly)\b", t, re.I):
        return
    for m in re.finditer(rf"^({CAP}) (wins|hosts) (?:the )?([\w ]{{5,42}})$", t):
        name, verb, event = m.groups()
        if re.search(r"\b(?:not|may|could|whether|if|denies)\b", t, re.I):
            continue
        role = "Winner" if verb == "wins" else "Host"
        yield name, f"{role} of the {event}", None, t
    m = re.fullmatch(rf"({NAME}) (?:beat|beats|defeat|defeats) ({NAME}) (\d+)[–-](\d+) in (?:the )?(.+ final)", t)
    if m and int(m[3]) > int(m[4]):
        a, b, x, y, event = m.groups()
        score = f"{x}–{y}"
        yield a, f"Side that beat {b} {score} in the {event}", CueEdit(
            "score", score, " " + score, (b, event)), t
        yield b, f"Side beaten {score} by {a} in the {event}", CueEdit(
            "score", score, " " + score, (a, event)), t
    m = re.fullmatch(rf"({CAP}) ({CAP}) leaves ({NAME}) for ({NAME}) in (.+?) deal", t)
    if m:
        first, last, old, new, fee = m.groups()
        yield last, f"{first} who moved from {old} to {new}", CueEdit(
            "previous_club", old, f" from {old}", (first, new)), t
        yield first, f"Given name of {last}, who moved from {old} to {new}", CueEdit(
            "previous_club", old, f" from {old}", (last, new)), t
        yield new, f"Destination for {first} {last} after {old}", None, t
        if re.fullmatch(r"[$£€₹]\s*\d[\d,]*(?:\.\d+)?(?:m|bn|k| million| billion)?", fee):
            yield "deal", f"{fee} agreement taking {last} to {new}", CueEdit(
                "fee", fee, fee + " ", (last, new)), t
    m = re.search(rf"(?:^| – )({CAP}) joins ({NAME}) as (?:new )?(manager|coach)$", t)
    if m:
        name, club, role = m.groups()
        yield name, f"New {role} at {club}", None, t
        yield role, f"Job {name} takes at {club}", None, t
    m = re.fullmatch(rf"({NAME}) replaces chief executive as it issues (?:fresh |new )?profit warning", t)
    if m:
        yield m[1], "Company replacing its CEO amid a profit warning", None, t
    m = re.fullmatch(rf"({NAME}) leaves interest rates on hold at ([\d.]+%)", t)
    if m:
        yield "rates", f"Interest figures held at {m[2]} by the {m[1]}", None, t
        yield "interest", f"Cost of borrowing held at {m[2]} by the {m[1]}", None, t
    m = re.fullmatch(rf"({NAME})[’']s economic growth slows (?:amid|after|as) (?:weak|falling) (\w+) spending", t)
    if m:
        yield m[1], f"Economy where growth slowed amid weak {m[2]} spending", None, t
        yield "growth", f"Economic expansion that slowed in {m[1]} amid weak {m[2]} spending", CueEdit(
            "spending_type", m[2], f" {m[2]}", (m[1],)), t
        yield "spending", f"Weak {m[2]} outlay accompanying slower growth in {m[1]}", None, t
    m = re.fullmatch(rf"({NAME}) raises (.+?) pay and bonuses after ([\d.]+%) (?:surge|rise) in (.+?) profit", t)
    if m:
        company, staff, pct, period = m.groups()
        yield "profit", f"{period.capitalize()} earnings up {pct} at {company}", CueEdit(
            "amount", pct, f" {pct}", (company, period.capitalize())), t
        yield "bonuses", f"Extras on top of {staff} pay at {company}", CueEdit(
            "staff", staff, f" {staff}", (company,)), t
    m = re.fullmatch(rf"({CAP}) to buy (?:US |UK )?([\w ]+) ({CAP}) in (.+?) deal", t)
    if m:
        buyer, sector, target, fee = m.groups()
        yield target, f"{sector.capitalize()} targeted by {buyer} for {fee}", None, t
        yield buyer, f"Company planning a {fee} purchase of {target}", None, t
    m = re.fullmatch(rf"({CAP} {CAP}) to star in ({CAP} {CAP}) biopic", t)
    if m:
        actor, subject = m.groups()
        yield "biopic", f"Film genre for the story of {subject} starring {actor}", None, t
        for name, cue, role in ((actor, subject, "star"), (subject, actor, "subject")):
            first, last = name.split()
            yield last, f"{first}, {role} of the {cue} biopic", None, t


def works(article):
    if article.topic != "entertainment":
        return
    t = article.title
    review = re.fullmatch(r"(.{2,40}) review [–—-] (.{8,90})", t)
    chart = re.match(r"Best (?:films|movies) of (\d{4}) in the (\w+): No (\d+) [–—-] (.+)$", t)
    if review:
        work, line = review.groups()
        if not re.search(r"(?:\b(?:film|cinema|director|movie|documentary|comedy)\b)", article.body, re.I):
            return
        context = f'Film reviewed as “{line}”'
        short = None
    elif chart:
        year, market, place, work = chart.groups()
        context = f"Film ranked No. {place} on the {market} list for {year}"
        short = None
    else:
        return
    parts = work.split()
    if len(parts) == 1:
        yield work, context, short, t
    elif len(parts) <= 4:
        for i in (0, len(parts)-1):
            if i == 0:
                cue, marker = " ".join(parts[1:]), "before"
            else:
                cue, marker = " ".join(parts[:-1]), "after"
            if cue.lower() in IGNORE:
                if chart:
                    yield parts[i], f"{context}, following “{cue}”", None, t
                continue
            if chart:
                clue = f'Word {marker} “{cue}” in the No. {place} film on the {market} list for {year}'
                edit = CueEdit("year", year, f" for {year}", (cue, place, market))
            else:
                clue = f'Word {marker} “{cue}” in a film title ({line})'
                edit = CueEdit("review", line, f" ({line})", (cue,))
            yield parts[i], clue, edit, t


def names(article):
    """Match a full name in running text and an independent news hook in the headline."""
    title, body = article.title, article.body
    # Require evidence for both halves together, never infer a name from co-occurrence.
    for match in re.finditer(rf"(?<![-\w])({CAP}) ({CAP})(?![-\w])", title):
        first, last = match.groups()
        pair = match.group()
        if ({first.lower(), last.lower()} & (IGNORE | ORGANISATIONS) or
                not re.search(rf"\b{re.escape(pair)}\b", body) or
                re.search(rf"{CAP} $", title[:match.start()]) or
                re.match(rf" {CAP}\b", title[match.end():])):
            continue
        # Look for a stand-alone surname in prose, avoiding organisations and works.
        if not re.search(rf"(?<!{re.escape(first)} )\b{last}\b (?:said|says|has|had|was|is|will|"
                         r"joined|told|did|made|scored|would|came|played|left|also|took|won)\b", body):
            continue
        cues = [c for c in anchors(title, last) if first not in c.split()]
        tail = title[match.end():]
        child = re.match(rf"[’']s (son|daughter) ({CAP})\b", tail)
        if child:
            yield first, f"First name of {last}, whose {child[1]} is {child[2]}", None, title
            yield last, f"Surname of {first}, whose {child[1]} is {child[2]}", None, title
            continue
        if re.match(r" on (?:getting|winning|playing|making|joining|leaving|losing|the|his|her) ", tail):
            focus = re.split("[,:‘’]", tail[4:])[0]
            if 8 <= len(focus) <= 52 and not focus.endswith((" a", " an", " the", " of")):
                cues = [focus]
        if not cues:
            chart = re.search(r"albums of (\d{4}): No (\d+)", title)
            if not chart:
                continue
            cues = [f"No. {chart[2]} album of {chart[1]}"]
        cue = ", ".join(cues[:2])
        for answer, label, hint in ((last, "Surname", first), (first, "First name", last)):
            edit = None
            if len(cues) > 1 and len(cues[0]) >= 4:
                edit = CueEdit("context", cues[1], f", {cues[1]}", (hint, cues[0]))
            yield answer, f"{label} of {hint} ({cue})", edit, title


def lead(article):
    """Read named works, results and attributions from the lead, preserving their direction."""
    title = article.title
    for line in article.body.splitlines()[:3]:
        if BAD.match(line):
            continue
        if article.topic == "entertainment" and " review " not in title:
            releases = re.findall(rf"\b({CAP}): ({NAME})(?=[,.;]| and | or | are | is |$)", line)
            for series, subtitle in releases:
                if not re.search(r"\b(?:films?|movies?|cinemas?|sequel)\b", line, re.I):
                    continue
                if series.lower() in IGNORE or subtitle.lower() in IGNORE:
                    continue
                if len(releases) == 2 and releases[0][0] != releases[1][0]:
                    other, part = next((a, b) for a, b in releases if a != series)
                    if not re.search(r"\b(released|playing|opening|movies|screens)\b", line, re.I):
                        continue
                    yield series, f"Series with “{subtitle}” on screens alongside “{other}: {part}”", None, line
                    yield subtitle, f"Subtitle of the {series} film showing alongside “{other}: {part}”", None, line
                elif series in title.split() and len(subtitle.split()) == 1:
                    yield series, f"Film series with the subtitle “{subtitle}”", None, line
        if article.topic == "sports":
            result = re.match(rf"({CAP}) [^.!?]{{0,90}}?(\d+)[-–](\d+) win "
                              rf"(?:at|over|against) (?:[\w-]+-placed )?({NAME})[.,]", line)
            if result and result[1] in title.split() and int(result[2]) > int(result[3]):
                team, x, y, rival = result.groups()
                if not re.search(r"\b(?:denied|lost|recalled|missed|without|after|previous)\b",
                                 result[0], re.I):
                    yield team, f"Side that defeated {rival} {x}–{y}", None, line
                    yield rival, f"Team beaten {x}–{y} by {team}", None, line
        said = re.match(rf"({CAP}) ({CAP}) (?:has |had )?(?:said|insisted|claimed|told)\b", line)
        if said and said[2] in title.split() and said[1] not in title.split():
            first, last = said.groups()
            if {first.lower(), last.lower()} & (ORGANISATIONS | IGNORE):
                continue
            cues = anchors(title, last)
            if cues:
                yield first, f"First name of {last} ({cues[0]})", None, line


def details(article):
    """Use explicit roles next to a name in the article, tied to a headline cue."""
    title = article.title
    for line in article.body[:1600].splitlines():
        if BAD.match(line):
            continue
        # Explicit noun phrases in the lead can supply a new fact even if
        # no personal name appeared in the headline.
        for m in re.finditer(rf"\b({CAP})[’']s ({CAP}) (?:factory|plant) in ({CAP})\b", line):
            if not ({"car", "production", "manufacturing", "automaker"} & set(tokens(title))):
                continue
            owner, product, town = m.groups()
            yield town, f"Location of {owner}’s {product} factory", None, line
            yield owner, f"Owner of the {product} factory in {town}", None, line
        if article.topic == "entertainment" and " review " in title:
            for m in re.finditer(rf"\b(?:actor|actress) ({CAP}) ({CAP}) (?:plays|is) (?:a \w+ )?({CAP})\b", line):
                first, last, part = m.groups()
                if re.search(rf"\b{part}\b", article.body[:300]):
                    film = title.split(" review ")[0]
                    yield last, f"{first} who plays {part} in “{film}”", None, line
                    yield first, f"Given name of {last}, who plays {part} in “{film}”", None, line
    for m in re.finditer(rf"\b(writer-director|director|filmmaker|actor|actress|manager|coach|"
                         rf"captain|goalkeeper|striker|midfielder|governor|singer|rapper|"
                         rf"chief executive|chair|chancellor|minister|defender|substitute) ({CAP}) ({CAP})\b", article.body):
        role, first, last = m.groups()
        if {last.lower(), first.lower()} & (IGNORE | ORGANISATIONS) or m.start() > 1800:
            continue
        line = next(line for line in article.body.splitlines() if m.group() in line)
        if BAD.match(line) or re.match(rf"[-\w]| {CAP}\b", article.body[m.end():]):
            continue
        cues = [c for c in anchors(title, last) if first not in c.split() and len(c) >= 3]
        work = re.match(r"^(.+?) review ", title)
        if work:
            cues = [work[1]]
        # Role alone is weak. Require a named link in the same paragraph or
        # an explicit headline subject. Film credits may refer to the reviewed work.
        cue = next((c for c in cues if c in line or
                    re.search(rf"\b{last}\b", title) or
                    (work and ((role in ("director", "writer-director") and m.start() < 600)
                               or (role in ("actor", "actress") and " plays " in line)))), None)
        if not cue or cue in (first, last) or len(cue) > 35:
            continue
        if re.search(r"\b(former|ex|previous|then|assistant|deputy|interim|acting)(?: \w+)?[- ]$",
                     article.body[:m.start()], re.I):
            continue
        if f"The {cue}" in title:
            cue = f"The {cue}"
        for answer, label, hint in [(last, "Surname", first), (first, "First name", last)]:
            clue = f"{label} of {role} {hint} ({cue})"
            shorter = CueEdit("role", role, f" {role}", (hint, cue))
            if work and role in ("director", "writer-director") and label == "Surname":
                clue = f"Director of “{cue}”, by surname (given name {first})"
                shorter = CueEdit("given_name", first, f" (given name {first})", (cue, "Director"))
            yield answer, clue, shorter, line


def normal(clue):
    return tuple(re.findall(r"[a-z]+|\d+", ascii_text(clue).lower()))


def location(article, evidence):
    if evidence == article.title:
        return "headline"
    return f"paragraph {article.body.splitlines().index(evidence)+1}"


def cue_source(article, evidence, value):
    """Check contiguous text at the matched relation, never elsewhere in the pool."""
    def clean(text):
        return text.casefold().replace("–", "-")
    pattern = rf"(?<!\w){re.escape(clean(value))}(?!\w)"
    for text in (evidence, article.title):
        if value.strip() and re.search(pattern, clean(text)):
            return dict(value=value, location=location(article, text))
    raise ValueError("unsupported_cue")


@dataclass(frozen=True)
class CuePair:
    direct: Candidate
    indirect: Candidate
    edit: CueEdit
    relation: str

    def evidence(self):
        parent = self.direct
        # Re-check the matched relation. A club or fee elsewhere in the
        # article does not establish that it belongs to this transfer.
        rule = next((r for r in RULES if r.__name__ == self.relation), None)
        if not rule or not any(
                word(raw) == parent.answer and text == parent.clue
                and edit == self.edit and line == parent.evidence
                for raw, text, edit, line in rule(parent.article)):
            raise ValueError("unsupported_relation")
        if (self.indirect.article != parent.article or self.indirect.answer != parent.answer
                or self.indirect.evidence != parent.evidence
                or self.edit.shorten(parent.clue) != self.indirect.clue):
            raise ValueError("unverified_edit")

        def cite(value):
            return cue_source(parent.article, parent.evidence, value)

        return dict(url=parent.article.url, answer=parent.answer, relation=self.relation,
                    location=location(parent.article, parent.evidence),
                    direct=parent.clue, indirect=self.indirect.clue,
                    retained=[cite(x) for x in self.edit.retained],
                    removed=dict(kind=self.edit.kind, span=self.edit.fragment, **cite(self.edit.value)))


RULES = (events, works, details, lead, names, senses)


def extract(articles, audit=None, pairs=None):
    rejected = Counter()
    proposed = {}
    chosen_rule = {}
    competing = defaultdict(set)
    edits = {}

    def reject(why, article, raw="", text=""):
        rejected[why] += 1
        if audit is not None:
            audit.append(dict(reason=why, url=article.url, term=raw, clue=text))

    for a in sorted(articles, key=lambda item: item.url):
        body = terms(a.body)
        if BAD.search(a.title.replace("…", "")):
            reject("unusable_headline", a)
            continue
        found = False
        for rule in RULES:
            for raw, direct, edit, evidence in rule(a):
                answer = word(raw)
                if not 3 <= len(answer) <= 9 or answer.lower() in IGNORE:
                    reject("length_or_filler", a, raw)
                    continue
                if answer not in body or answer not in terms(evidence):
                    reject("missing_support", a, raw)
                    continue
                indirect = None
                if edit is not None:
                    try:
                        for detail in (edit.value, *edit.retained):
                            cue_source(a, evidence, detail)
                    except ValueError:
                        reject("unsupported_cue", a, raw, direct)
                        continue
                    try:
                        indirect = edit.shorten(direct)
                    except ValueError as error:
                        reject(str(error), a, raw, direct)
                for style, clue in (("direct", direct), ("indirect", indirect)):
                    if not clue:
                        continue
                    if leaks(answer, clue) or answer.lower() in re.sub("[^a-z]", "", clue.lower()):
                        reject("leak", a, raw, clue)
                        continue
                    if BAD.search(clue) or not 3 <= len(clue.split()) <= 19 or len(clue) > 98:
                        reject("weak_or_long", a, raw, clue)
                        continue
                    key = (a.url, answer, style)
                    competing[normal(clue), len(answer)].add(answer)
                    if style == "direct":
                        chosen_rule.setdefault(key[:2], rule)
                    if chosen_rule.get(key[:2]) is not rule:
                        reject("lower_priority", a, raw, clue)
                        continue
                    if style == "indirect":
                        parent = proposed.get((a.url, answer, "direct"))
                        if not parent or (parent.clue, parent.evidence) != (direct, evidence):
                            reject("unmatched_parent", a, raw, clue)
                            continue
                    if key not in proposed:
                        proposed[key] = Candidate(answer, clue, style, a, evidence)
                        if style == "indirect":
                            edits[key[:2]] = CuePair(parent, proposed[key], edit, rule.__name__)
                    else:
                        reject("lower_priority", a, raw, clue)
                    found = True
        if not found:
            reject("no_supported_relation", a)
    result = []
    for c in proposed.values():
        if len(competing[normal(c.clue), len(c.answer)]) > 1:
            reject("ambiguous", c.article, c.answer, c.clue)
        else:
            result.append(c)
    direct = {(c.article.url, c.answer) for c in result if c.style == "direct"}
    final = []
    for c in result:
        if (c.article.url, c.answer) in direct:
            final.append(c)
            if pairs is not None and c.style == "indirect":
                key = (c.article.url, c.answer)
                pairs[key] = edits[key]
        else:
            reject("missing_direct", c.article, c.answer, c.clue)
    return final, dict(rejected)
