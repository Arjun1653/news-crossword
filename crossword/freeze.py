"""Reviewed player-v3 identity. Never derive the expected value from the current run."""
from . import contracts
from .creator.select import digest
from .player import reader, solver, strategy
from .validation import require


# Same source set and digest as the original player audit. This includes the
# referee, projection, vocabulary, strategy and shared board definitions.
PLAYER_V3 = "db8ef523e5bd920f14c4010f69ee1788640f64f9e61d1bef88ce2ee00336cb0d"
VOCABULARY = "ab183a7573d07225552bf50099fbe367d077c197c952c1c7d19c8d49355d33f4"
SEED = 1703
DEVELOPMENT = "2024-07-15"
TRAINING = frozenset(f"2026-12-{day}" for day in range(14, 19))
HOLDOUT = frozenset(("2026-12-31", "2027-01-01", "2027-01-02"))
OFFICIAL = contracts.Config(DEVELOPMENT, tuple(sorted(TRAINING)), tuple(sorted(HOLDOUT)),
                            "2027-01-03", "extractive", SEED, 24000)
# Digest of the reviewed date -> snapshot SHA-256 map, independent of all runs.
TRAINING_DIGEST = "eab93d4c6e087166d7d5e83b0a3b00c3ba8d092688235fda1b437a4306e20828"


def official_training_only(config):
    require(config == OFFICIAL, "official training requires the exact approved split and settings")


def player_lock(source):
    files = {k: v for k, v in source.items()
             if k.startswith("player/") or k in {"game.py", "contracts.py", "clues.py"}}
    identity = digest(files)
    require(identity == PLAYER_V3, "player-v3 fingerprint changed. Restore the reviewed sources")
    limits = dict(contracts.LIMITS)
    require(list(limits.items()) == [("sports_fan", 3), ("entertainment_fan", 4),
                                     ("current_affairs_fan", 6)], "reader limits changed")
    vocabulary = digest([dict(solver.DEFINITIONS), dict(solver.SYNONYMS)])
    require(vocabulary == VOCABULARY, "reader vocabulary changed")
    settings = (reader.HEADLINE_LIMIT, reader.SENTENCE_LIMIT, solver.PASSAGES,
                strategy.THRESHOLD, strategy.CLOSE, strategy.PENCIL_LIMIT)
    require(settings == (5, 8, 5, .35, .12, 5), "reader settings changed")
    return dict(version="player-v3", fingerprint=identity, files=files, vocabulary=vocabulary,
                limits=limits, full_text={p: p.removesuffix("_fan") for p in limits},
                remaining_topics="headlines only", headline_terms=reader.HEADLINE_LIMIT,
                sentence_terms=reader.SENTENCE_LIMIT, passages=solver.PASSAGES,
                threshold=strategy.THRESHOLD, pencil_gap=strategy.CLOSE,
                pencil_limit=strategy.PENCIL_LIMIT, model="deterministic local rules")


def development_only(config):
    require(config.development not in TRAINING | HOLDOUT,
            "reserved date cannot be used for development")


def rehearsal_only(config):
    require((TRAINING | HOLDOUT | {DEVELOPMENT}).isdisjoint(
        (config.development, *config.training, *config.evaluation)),
        "rehearsal cannot use the reserved split. Use baseline for development")
    dates = (*config.training, *config.evaluation)
    require(dates == tuple(sorted(dates)), "expected chronological training then evaluation")


# Pin the reviewed creator and analysis independently of local fixture dates.
# The run manifest additionally binds the full engine.
ANALYSIS = "294bcc273e41527e4cab54b93e8497350320afe947890681337d6daf28a7918f"


def analysis_lock(source, plan):
    files = {k: v for k, v in source.items() if k.startswith("creator/") or k in {
        "learning.py", "recovery.py", "engine.py", "news.py", "evaluation.py",
        "explanation.py", "validation.py", "observations.py"}}
    identity = digest(dict(files=files, plan=plan))
    require(identity == ANALYSIS, "frozen creator or analysis settings changed")
    return identity
