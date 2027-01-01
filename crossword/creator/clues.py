"""Extract short, attributable clues from headlines and sentences."""
from collections import Counter, defaultdict
import re
from ..clues import ascii_text, leaks, tokens
from ..contracts import Candidate

STOP = set("""The And But From This That Here Where When Why How Who What Can Are His Her Our
They All One Two Three New Last Just Read More For With After Now Before Yes She Not Its Also
While First Still Other Every Then There These Has Back Their Will Been About Would Have Had
Could You Was Into Out Only Than His Did See Get Some Even Monday Tuesday Wednesday Thursday
Friday Saturday Sunday January February March April May June July August September October
November December Photograph Guardian Newsletter During Well Most Since Next Both Many Four
Under Over Off Like Despite However Never Such Which Another Because Each Amid Day Does Year
Tomorrow Everyone Though God People Figures Companies Financial Found Residents Trainers Tickets Public Disused
Without Later Your Much Those Should Too Please Good Great Times Former Says Said""".lower().split())
COMMON = set("""album actor award budget champion coach concert deal director economy election
film final football government growth housing inflation injury interest league loan market medal
minister music office player profit race record singer song stadium stock team title trade trophy
victory vote winner bank banker bonuses cinema council court cricket currency defence drama
festival finance goal manager merger movie prize rates retail shares strike tennis tour trailer
wicket artist match public spending chargers sales""".split())


def passages(body):
    for paragraph in body.splitlines():
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", paragraph):
            yield sentence.strip()


def plausible(text):
    if not 30 <= len(text) <= 108 or len(text.split()) < 6 or len(text.split()) > 19:
        return False
    return not re.search(r"newsletter|photograph:|[【】]|sign up|read more|https?://|"
                         r"^(?:he|she|it|they|his|her|their|this|that|there|but|and|its)\b", text, re.I)


def extract(articles):
    variants = defaultdict(dict)
    rejected = Counter()
    for article in articles:
        counts = Counter(tokens(article.body))
        headline = set(tokens(article.title))
        for index, phrase in enumerate([article.title, *passages(article.body)]):
            if not plausible(phrase) or re.search(r"[<>#@]|https|(?:in|at) (?:UK |US )?cinemas", phrase):
                rejected["length_or_context"] += 1
                continue
            for match in re.finditer(r"\b[^\W\d_]{3,9}\b", phrase):
                raw = match.group()
                term = ascii_text(raw).lower()
                if (not re.fullmatch("[a-z]{3,9}", term) or term in STOP
                        or not (raw.istitle() or term in COMMON)
                        or (term not in headline and (counts[term] < 2 or not raw.istitle()))
                        or not counts[term]):
                    continue
                if match.start() == 0 and term not in headline and term not in COMMON:
                    continue
                if phrase[match.end():].startswith("-") or phrase[:match.start()].endswith("-"):
                    continue
                clue = (phrase[:match.start()] + "____" + phrase[match.end():]).rstrip(".")
                if leaks(term, clue):
                    rejected["leak"] += 1
                    continue
                # At least one other distinguishing cue must survive masking.
                cues = {t for t in tokens(clue) if t not in STOP and len(t) > 3}
                if len(cues) < 2:
                    rejected["weak"] += 1
                    continue
                names = re.findall(r"\b[A-Z][a-z]{2,}|\d{2}", clue[1:])
                if index and (not names or (not cues.intersection(headline) and len(names) < 2)):
                    rejected["generic_body"] += 1
                    continue
                style = "direct" if index == 0 else "indirect"
                candidate = Candidate(term.upper(), clue, style, article, phrase)
                key = (article.url, candidate.answer)
                quality = (term not in headline, term not in COMMON, min(counts[term], 6),
                           -abs(75 - len(clue)), -index)
                old = variants[key].get(style)
                if old is None or quality > old[0]:
                    variants[key][style] = quality, candidate
    grouped = defaultdict(list)
    competing = defaultdict(set)
    for choices in variants.values():
        for rank, c in choices.values():
            competing[c.clue.lower(), len(c.answer)].add(c.answer)
            grouped[c.article.url].append((rank, c))
    result = []
    for url, choices in sorted(grouped.items()):
        kept = set()
        for _, c in sorted(choices, key=lambda pair: pair[0], reverse=True):
            if len(competing[c.clue.lower(), len(c.answer)]) > 1:
                rejected["ambiguous"] += 1
                continue
            if c.answer not in kept and len(kept) >= 7:
                continue
            kept.add(c.answer)
            result.append(c)
    return result, dict(rejected)
