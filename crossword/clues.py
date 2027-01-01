"""Small local baseline using only dated text, without model or network calls."""
import re
import unicodedata
from .contracts import Candidate


def ascii_text(text):
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def tokens(text):
    return re.findall("[a-z]+", ascii_text(text).lower())


def leaks(answer, clue):
    return answer.lower() in "".join(tokens(clue))


def starters(article):
    """Simple development probe. Require both title and body evidence."""
    body = set(tokens(article.body))
    for match in re.finditer(r"\b[A-Z][a-z]{2,8}\b", article.title):
        word = match.group()
        if word.lower() not in body or word in {"The", "How", "Why", "What", "This"}:
            continue
        clue = article.title[:match.start()] + "____" + article.title[match.end():]
        if not leaks(word, clue):
            yield Candidate(word.upper(), clue, "direct", article, article.title)
