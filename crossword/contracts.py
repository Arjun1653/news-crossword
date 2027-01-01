"""Immutable domain objects. Only Board and Slot cross the solver boundary."""
from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path
import re

SIZE, WORDS = 9, 8
LIMITS = {"sports_fan": 3, "entertainment_fan": 4, "current_affairs_fan": 6}
INTERESTS = tuple(name.removesuffix("_fan") for name in LIMITS)
TOPICS = (*INTERESTS, "other")


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Expected a date in YYYY-MM-DD format")
    return date.fromisoformat(value)


@dataclass(frozen=True)
class Config:
    development: str
    training: tuple[str, ...]
    evaluation: tuple[str, ...]
    submission: str
    provider: str
    seed: int
    search_budget: int

    def __post_init__(self):
        if len(self.training) != 5 or len(self.evaluation) != 3:
            raise ValueError("Expected five training and three evaluation dates")
        dates = [day(x) for x in (self.development, *self.training, *self.evaluation)]
        cutoff = day(self.submission)
        if len(set(dates)) != len(dates) or max(dates) >= cutoff:
            raise ValueError("All news dates must be distinct and precede submission")
        if (cutoff - timedelta(days=1)).isoformat() not in self.evaluation:
            raise ValueError("Evaluation must include the day before submission")
        if self.provider != "extractive":
            raise ValueError("Unavailable provider. This build supports extractive only")
        if type(self.seed) is not int or type(self.search_budget) is not int or self.search_budget < 1:
            raise ValueError("Expected integer seed and positive search budget")

    @classmethod
    def load(cls, path):
        values = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(values, dict):
            raise ValueError("Expected a JSON configuration object")
        for key in ("training", "evaluation"):
            if not isinstance(values.get(key), list):
                raise ValueError(f"Missing date array {key}")
            values[key] = tuple(values[key])
        try:
            return cls(**values)
        except TypeError as exc:
            raise ValueError("Missing or unknown configuration settings") from exc


@dataclass(frozen=True)
class Article:
    title: str
    url: str
    published_at: str
    topic: str
    body: str

    def source(self):
        return dict(title=self.title, url=self.url, published_date=self.published_at[:10])


@dataclass(frozen=True)
class Candidate:
    answer: str
    clue: str
    style: str
    article: Article
    evidence: str


@dataclass(frozen=True)
class Slot:
    id: str
    direction: str
    row: int
    col: int
    length: int
    clue: str

    def cells(self):
        for i in range(self.length):
            yield (self.row - 1 + i * (self.direction == "down"),
                   self.col - 1 + i * (self.direction == "across"))


@dataclass(frozen=True)
class Board:
    grid: tuple[str, ...]
    slots: tuple[Slot, ...]


@dataclass(frozen=True)
class Puzzle:
    grid: tuple[str, ...]
    entries: tuple[Candidate, ...]
    slots: tuple[Slot, ...]

    def masked(self):
        return Board(tuple(re.sub("[A-Z]", ".", row) for row in self.grid), self.slots)
