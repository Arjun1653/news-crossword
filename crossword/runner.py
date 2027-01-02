"""Run five atomic training rounds and a separate, read-only evaluation."""
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
from time import perf_counter
from uuid import uuid4

from . import recovery
from .contracts import LIMITS, day
from .creator.crossings import opportunities, project, routes
from .creator.generation import allocation, verify_search
from .creator.select import candidate_id, digest, totals
from .creator.decision import compare_selectors
from .engine import prepare, export
from .evaluation import compare
from .freeze import development_only, legacy_only, player_lock
from .game import play_all, public_board, sessions
from .learning import RULE, checked_state, contributions, profile, update
from .validation import require, validate_round

IST = timezone(timedelta(hours=5, minutes=30))


def now():
    return datetime.now(IST).isoformat(timespec="seconds")


def write(path, value, lines=False):
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    data = ("\n".join(json.dumps(item, sort_keys=True) for item in value) if lines
            else json.dumps(value, indent=2, sort_keys=True))
    temp.write_text(data + "\n", encoding="utf-8")
    temp.replace(path)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def lock(path, obj):
    if path.exists():
        require(digest(read(path)) == digest(obj), f"Locked inputs changed at {path}. Use a new run")
    else:
        write(path, obj)


def run_path(root, name):
    require(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name),
            "supply an explicit --run-id using letters, digits, hyphens or underscores")
    require(name.casefold() not in {"official", "creator", "player", "player-v3", "qa",
                                     "previews", "submission"}
            and not re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", name, re.I),
            "reserved run ID. Use a fresh ID")
    out = root / name
    require(root.resolve() == root.absolute() and out.resolve() == root.absolute() / name
            and not out.is_symlink(), "run paths must not redirect to another location")
    return out


def fingerprint(config, data, dates):
    base = Path(__file__).parent
    source = {p.relative_to(base).as_posix(): sha256(p.read_bytes()).hexdigest()
              for p in sorted(base.rglob("*.py"))}
    policy = player_lock(source)
    return dict(settings=json.loads(json.dumps(asdict(config))), python=platform.python_version(),
                code=digest(source), player=policy["fingerprint"], policy=policy,
                seed=config.seed, learning_rule=RULE, search=allocation(config.seed, config.search_budget),
                snapshots={d: sha256((data / f"{day(d)}.json").read_bytes()).hexdigest() for d in dates},
                dependencies="stdlib", provider=config.provider, calls=0, cost=0)


def trial(board, pool, puzzle_id, date):
    result, _ = _observed_trial(board, pool, puzzle_id, date)
    return result


def _observed_trial(board, pool, puzzle_id, date):
    memories = sessions(pool)
    plays, traces = play_all(board, memories)
    result = export(board, puzzle_id, date, plays)
    rebuilt, observations = validate_round(result)
    require(rebuilt.slots == board.slots, "exported board differs from the played board")
    evidence = dict(puzzle=result, masked=asdict(public_board(board)), traces=traces)
    return evidence, observations


def _crossings(board, support, prior, before, winner):
    plan = opportunities(board, support)
    rate = recovery.summary(checked_state(before)["retries"])
    projected = {}
    for name in LIMITS:
        bases = {s.id: prior[f"{name}/{s.id}"]["base"] for s in board.slots}
        projected[name] = project(plan["edges"], bases, rate["coefficient"])
    predicted = totals(projected)
    require(digest(winner["edges"]) == digest(plan["edges"]) and predicted == winner["predicted"],
            "selected crossing predictions do not reconcile")
    return plan | dict(projection=projected, coefficient=rate["coefficient"],
                       routes=routes(plan["edges"], projected))


def development(config, data, out):
    development_only(config)
    date = config.development
    pool, candidates, boards, stats = prepare(config, date, data)
    comparison = compare_selectors(boards, candidates, {})
    ranking = comparison["ranking"]
    board = boards[ranking[0]["id"]]
    prior = profile({}, board)
    plan = _crossings(board, stats["support"], prior, {}, ranking[0])
    result, observations = _observed_trial(board, pool, "dev", date)
    write(out / "dev.json", result["puzzle"])
    write(out / "dev.accessibility.json", dict(version=RULE, before=prior))
    write(out / "dev.crossings.json", dict(version=RULE, plan=plan,
                                           observed=recovery.measure(board, observations, plan)))
    write(out / "dev.observations.json", [asdict(s) for s in observations])
    write(out / "dev.trace.json", result | dict(search=stats) | comparison)
    return stats | dict(plays=result["puzzle"]["plays"])


def _commitment(number, date, search, comparison):
    return dict(round=number, date=date, search_digest=digest(search),
                comparison_digest=digest(comparison), selection=comparison["selection"])


def checkpoint(record, expected, date, before, config=None, *, history=(), commitment=None):
    require(record["digest"] == digest(record["content"]), "damaged checkpoint")
    content = record["content"]
    log = content["log"]
    require(log["round"] == expected and log["date"] == date
            and content["before"] == before and content["puzzle"]["news_date"] == date,
            "checkpoint sequence mismatch")
    search = content["search"]
    try:
        ids = [row["id"] for row in content["ranking"]]
        boards, candidates = verify_search(search, before, ids, config)
        comparison = compare_selectors(boards, candidates, before, history=history)
        require(all(digest(content.get(key)) == digest(comparison[key])
                    for key in ("ranking", "initial_ranking", "evidence"))
                and digest(log.get("selection")) == digest(comparison["selection"]),
                "selection evidence differs from reconstructed rankings")
        if commitment is not None:
            require(digest(commitment) == digest(_commitment(expected, date, search, comparison)),
                    "pre-play selection lock mismatch")
    except (KeyError, TypeError, IndexError, AttributeError) as error:
        raise ValueError("incomplete selection evidence") from error
    require(log["generation_digest"] == digest(search["generation"])
            and log["pool_digest"] == search["pool_digest"], "inconsistent generation trace")
    board, observations = validate_round(content["puzzle"])
    require(digest(content.get("observations")) == digest([asdict(s) for s in observations]),
            "recorded observations differ from public attempts")
    winner = comparison["selection"]["selected"]
    require(candidate_id(board) == winner, "played board differs from selection")
    board = boards[winner]
    require([e.style for e in board.entries] == content.get("styles")
            and export(board, f"round-{expected}", date, content["puzzle"]["plays"]) == content["puzzle"],
            "selected wording differs from creator evidence")
    require(digest(content.get("masked")) == digest(asdict(board.masked())),
            "masked board differs from selection")
    prior = profile(before, board)
    plan = _crossings(board, content["search"]["support"], prior, before, content["ranking"][0])
    after, scores, changes, report = update(before, board, observations, plan)
    require(digest(content.get("crossings")) == digest(dict(plan=plan, observed=report))
            and digest(log.get("recovery")) == digest(recovery.log_entry(report)),
            "crossing evidence differs from pre-play rivals or public attempts")
    require(digest(content.get("contributions")) ==
            digest(contributions(expected, board, observations, report)),
            "selection inputs differ from public attempts")
    expected_profile = dict(version=RULE, before=prior, after=profile(after, board))
    require(digest(content.get("accessibility")) == digest(expected_profile),
            "accessibility estimates differ from creator evidence")
    require(digest(after) == digest(content["after"]) and scores == log["readers"]
            and changes == log["changes"] and log["before"] == digest(before)
            and log["after"] == digest(after),
            "checkpoint observations do not reconcile")
    return after, log


def legacy_run(config, out, submission):
    legacy_only(config)
    run_path(out.parent, out.name)
    require(submission.resolve() == (out / "submission").absolute(),
            "submission must be inside this run")
    path = out / "manifest.json"
    if out.exists() and any(out.iterdir()):
        prior = read(path) if path.is_file() and not path.is_symlink() else None
        require(isinstance(prior, dict) and prior.get("kind") == "paired-v1"
                and isinstance(prior.get("started"), str),
                "directory belongs to another run. Use a fresh ID")


def _resume(path, i, date, counts, config, history):
    locked = path.parent.parent / "selections" / path.name
    require(locked.is_file() and not locked.is_symlink(), "missing pre-play selection lock")
    record = read(path)
    commitment = read(locked)
    require(isinstance(commitment, dict), "invalid pre-play selection lock")
    result = checkpoint(record, i, date, counts, config, history=history, commitment=commitment)
    history.extend(record["content"]["contributions"])
    return result


def train(config, data, out, submission):
    legacy_run(config, out, submission)
    manifest = fingerprint(config, data, config.training)
    manifest["kind"] = "paired-v1"
    path = out / "manifest.json"
    manifest["started"] = read(path)["started"] if path.exists() else now()
    lock(path, manifest)
    counts, logs, history = {}, [], []
    for i, date in enumerate(config.training, 1):
        path = out / "rounds" / f"{i}.json"
        if not path.exists():
            start = perf_counter()
            pool, candidates, boards, stats = prepare(config, date, data, generation_state=counts)
            comparison = compare_selectors(boards, candidates, counts, history=history)
            selection = comparison["selection"]
            board = boards[selection["selected"]]
            ranking = comparison["ranking"]
            commitment = _commitment(i, date, stats, comparison)
            lock(out / "selections" / path.name, commitment)
            prior = profile(counts, board)
            plan = _crossings(board, stats["support"], prior, counts, ranking[0])
            result, observations = _observed_trial(board, pool, f"round-{i}", date)
            after, readers, changes, report = update(counts, board, observations, plan)
            log = dict(round=i, date=date, readers=readers, selection=selection,
                       generation_digest=digest(stats["generation"]),
                       recovery=recovery.log_entry(report),
                       changes=changes, before=digest(counts), after=digest(after),
                       timestamp=now(), pool_digest=stats["pool_digest"])
            content = result | dict(log=log, search=stats, before=counts, after=after,
                                   crossings=dict(plan=plan, observed=report),
                                   accessibility=dict(version=RULE, before=prior,
                                                      after=profile(after, board)),
                                   observations=[asdict(s) for s in observations],
                                   contributions=contributions(i, board, observations, report),
                                   ranking=ranking, initial_ranking=comparison["initial_ranking"],
                                   evidence=comparison["evidence"],
                                   styles=[e.style for e in board.entries],
                                   elapsed_seconds=round(perf_counter()-start, 4))
            record = dict(content=content, digest=digest(content))
            checkpoint(record, i, date, counts, config, history=history, commitment=commitment)
            write(path, record)
        counts, log = _resume(path, i, date, counts, config, history)
        logs.append(log)
    lock(out / "frozen.json", dict(initial={}, learned=counts, manifest=digest(manifest)))
    write(out / "improvement.jsonl", logs, lines=True)
    write(submission / "improvement.jsonl", logs, lines=True)
    return [dict(round=x["round"], scores={k: v["solved"] for k, v in x["readers"].items()},
                 changed=x["selection"]["changed"]) for x in logs]


def evaluate(config, data, out, submission, submission_date):
    legacy_run(config, out, submission)
    require(submission_date == config.submission, "submission day differs from the locked split")
    manifest = read(out / "manifest.json")
    current = fingerprint(config, data, config.training)
    require(manifest == dict(current, kind="paired-v1", started=manifest["started"]),
            "training inputs changed")
    frozen = read(out / "frozen.json")
    counts, logs, history = {}, [], []
    for i, date in enumerate(config.training, 1):
        counts, log = _resume(out / "rounds" / f"{i}.json", i, date, counts, config, history)
        logs.append(log)
    require(frozen == dict(initial={}, learned=counts, manifest=digest(manifest)), "state mismatch")
    # Require all snapshots and lock all three pairs before measuring a single score.
    lock(out / "evaluation.json", fingerprint(config, data, config.evaluation))
    selected = []
    for i, date in enumerate(config.evaluation, 1):
        pool, candidates, boards, stats = prepare(config, date, data)
        decision = compare_selectors(boards, candidates, frozen["learned"], history=history)
        ranks = {"initial": decision["initial_ranking"], "learned": decision["ranking"]}
        ids = {v: records[0]["id"] for v, records in ranks.items()}
        lock(out / "choices" / f"{i}.json", json.loads(json.dumps(
            dict(date=date, ids=ids, search=stats, ranks=ranks, selection=decision["selection"]))))
        selected.append((date, pool, {v: boards[k] for v, k in ids.items()}))
    pairs, finals = [], []
    for i, (date, pool, options) in enumerate(selected, 1):
        results = {}
        for version in ("learned", "initial"):
            name = f"final-{i}" if version == "learned" else f"baseline-{i}"
            result = trial(options[version], pool, name, date)
            lock(out / "evaluation" / f"{name}.json", json.loads(json.dumps(result)))
            results[version] = result["puzzle"]["plays"]
            if version == "learned":
                finals.append(result["puzzle"])
        pairs.append((date, results["initial"], results["learned"]))
    comparison = compare(pairs)
    lock(out / "comparison.json", comparison)
    for puzzle in finals:
        write(submission / (puzzle["puzzle_id"] + ".json"), puzzle)
    write(submission / "improvement.jsonl", logs, lines=True)
    return comparison
