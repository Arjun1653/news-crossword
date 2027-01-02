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

from . import freeze, recovery
from .contracts import LIMITS, day
from .creator.crossings import opportunities, project, routes
from .creator.generation import allocation, verify_search
from .creator.select import candidate_id, digest, totals
from .creator.decision import CRITERIA, compare_selectors
from .engine import prepare, export
from .creator.features import KEYS
from .creator.grid import DIVERSITY_PERIOD
from .evaluation import ARMS, CONTRASTS, RATES, audit_summary, compare, flags, samples, visible
from .news import load_pool
from .explanation import explain_round
from .freeze import SEED, analysis_lock, development_only, rehearsal_only, player_lock
from .game import play_all, public_board, sessions
from .learning import ANCHORS, DETAIL_WEIGHT, WEIGHT, RULE, checked_state, contributions, profile, update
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
    require(not path.is_symlink(), f"Invalid lock path at {path}")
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
    analysis = protocol()
    pin = analysis_lock(source, analysis)
    return dict(settings=json.loads(json.dumps(asdict(config))), python=platform.python_version(),
                code=digest(source), player=policy["fingerprint"], policy=policy,
                seed=config.seed, learning_rule=RULE, search=allocation(config.seed, config.search_budget),
                snapshots={d: sha256((data / f"{day(d)}.json").read_bytes()).hexdigest() for d in dates},
                analysis=analysis, analysis_digest=pin,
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
    prior = profile({}, board, stats["support"])
    plan = _crossings(board, stats["support"], prior, {}, ranking[0])
    result, observations = _observed_trial(board, pool, "dev", date)
    write(out / "dev.json", result["puzzle"])
    write(out / "dev.accessibility.json", dict(version=RULE, before=prior))
    write(out / "dev.crossings.json", dict(version=RULE, plan=plan,
                                           observed=recovery.measure(board, observations, plan)))
    write(out / "dev.observations.json", [asdict(s) for s in observations])
    write(out / "dev.trace.json", result | dict(search=stats) | comparison)
    return stats | dict(plays=result["puzzle"]["plays"])


def _commitment(number, date, search, comparison, previous):
    return dict(round=number, date=date, search_digest=digest(search), previous=digest(previous),
                comparison_digest=digest(comparison), selection=comparison["selection"])


def _round_log(number, date, timestamp, before, after, readers, changes, *,
               sessions, prior, updated, plan, report, refs, previous, comparison,
               search, candidates, boards):
    """Allowlist the exported fields. Keep private traces and source text out of the log."""
    explanation = explain_round(number, previous, sessions=sessions, prior=prior, updated=updated,
                                plan=plan, report=report, contributions=refs, comparison=comparison,
                                generation=search["generation"], candidates=candidates, boards=boards)
    return dict(round=number, date=date, timestamp=timestamp, readers=readers, changes=changes,
                before=digest(before), after=digest(after), recovery=recovery.log_entry(report),
                selection=comparison["selection"], explanation=explanation,
                pool_digest=search["pool_digest"], generation_digest=digest(search["generation"]))


def checkpoint(record, expected, date, before, config=None, *, history=(), commitment=None,
               previous=None):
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
            require(digest(commitment) == digest(_commitment(expected, date, search, comparison, previous)),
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
    prior = profile(before, board, search["support"])
    plan = _crossings(board, content["search"]["support"], prior, before, content["ranking"][0])
    after, scores, changes, report = update(before, board, observations, plan)
    require(digest(content.get("crossings")) == digest(dict(plan=plan, observed=report))
            and digest(log.get("recovery")) == digest(recovery.log_entry(report)),
            "crossing evidence differs from pre-play rivals or public attempts")
    refs = contributions(expected, board, observations, report, plan=plan)
    require(digest(content.get("contributions")) == digest(refs),
            "selection inputs differ from public attempts")
    expected_profile = dict(version=RULE, before=prior, after=profile(after, board, search["support"]))
    require(digest(content.get("accessibility")) == digest(expected_profile),
            "accessibility estimates differ from creator evidence")
    require(digest(after) == digest(content["after"]) and scores == log["readers"]
            and changes == log["changes"] and log["before"] == digest(before)
            and log["after"] == digest(after),
            "checkpoint observations do not reconcile")
    timestamp = log.get("timestamp")
    require(isinstance(timestamp, str) and datetime.fromisoformat(timestamp).utcoffset() == IST.utcoffset(None)
            and datetime.fromisoformat(timestamp).isoformat(timespec="seconds") == timestamp,
            "invalid round timestamp")
    verified = _round_log(expected, date, timestamp, before, after, scores, changes,
                          sessions=observations, prior=prior, updated=expected_profile["after"],
                          plan=plan, report=report, refs=refs, previous=previous,
                          comparison=comparison, search=search, candidates=candidates, boards=boards)
    require(digest(log) == digest(verified), "explanation or log differs from verified evidence")
    return after, log


def protocol():
    """Versioned analysis plan included in both input manifests."""
    return dict(version="four-way-v2", rule=RULE, anchors=dict(ANCHORS),
                defaults=dict(seed=SEED, budget=24000, allocation=allocation(SEED, 24000)),
                parent=[2, 2], child_weight=WEIGHT, refinement_weight=DETAIL_WEIGHT,
                diversity=dict(period=DIVERSITY_PERIOD, gap_tier=.25, profile_bins=4),
                uncertainty="independent slots with uniform order and absorbing miss limits",
                competition="shared named or numeric cue, unresolved after predicted crossings",
                features={k: sorted(v) for k, v in KEYS.items()},
                prior="remaining parent share across group, type and cue", crossing="best-edge-v1",
                retries="half the distinguishing Beta(2,2) mean", variants_per_layout=3,
                ranking=[*CRITERIA, "stable_id"], band=[5, 6],
                arms={k: list(v) for k, v in ARMS.items()}, selectors=["initial", "learned"],
                primary="D-A", contrasts=list(CONTRASTS), delivery="D",
                metrics=["hits", "mean_distance", "worst_distance", "by_reader",
                         "quits", "unattempted", "perfect_dates"],
                audit=dict(method="visible census", cap=None, weighting="equal dates",
                           rates=list(RATES)), outputs=["rounds/", "selections/", "improvement.jsonl",
                           "frozen.json", "choices/", "evaluation.json", "evaluation/",
                           "comparison.json", "audit/", "pool-audit.json", "submission/"])


def sealed(content):
    return dict(content, integrity=digest(content))


def verified(path):
    require(path.is_file() and not path.is_symlink(), f"Missing lock at {path}")
    value = read(path)
    require(isinstance(value, dict), f"Invalid lock at {path}")
    check = value.pop("integrity", None)
    require(check == digest(value), f"Locked inputs changed at {path}")
    return value


def _training_inputs(config, data, out, submission, official, *, verify=False):
    """Authorise the mode before opening any snapshot or creating output."""
    require(type(official) is bool, "expected an explicit training mode")
    if official:
        freeze.official_training_only(config)
        kind = "official-training-v2"
    else:
        rehearsal_only(config)
        kind = "four-way-v2"
    run_path(out.parent, out.name)
    require(submission.resolve() == (out / "submission").absolute(),
            "submission must be inside this run")
    names = {f"{i}.json" for i in range(1, 6)}
    for folder in (out / "rounds", out / "selections"):
        require(folder.resolve() == folder.absolute(), "redirected training directory")
        require(all(p.name in names and not p.is_symlink() for p in folder.glob("*.json")),
                "unexpected training record")
    path = out / "manifest.json"
    if verify:
        require((out / "frozen.json").is_file(), "complete training before evaluation")
    if verify or (out.exists() and any(out.iterdir())):
        prior = read(path) if path.is_file() and not path.is_symlink() else None
        require(isinstance(prior, dict) and prior.get("kind") == kind
                and isinstance(prior.get("started"), str),
                "directory belongs to another run. Use a fresh ID")
        verified(path)
    if official:
        for date in config.training:
            snapshot = data / f"{date}.json"
            require(snapshot.resolve() == snapshot.absolute(), "redirected training snapshot")
    inputs = fingerprint(config, data, config.training)
    if official:
        require(digest(inputs["snapshots"]) == freeze.TRAINING_DIGEST,
                "official training snapshots differ from the reviewed inputs")
    return dict(inputs, kind=kind)


def _frozen(out, manifest, counts, logs):
    return dict(initial={}, learned=counts, manifest=digest(manifest), log=digest(logs),
                rounds=[read(out / "rounds" / f"{i}.json")["digest"] for i in range(1, 6)])


def _logs(out, submission, logs, *, restore=False):
    for path in (out / "improvement.jsonl", submission / "improvement.jsonl"):
        if restore and not path.exists():
            write(path, logs, lines=True)
        expected = "".join(json.dumps(item, sort_keys=True) + "\n" for item in logs)
        require(path.is_file() and not path.is_symlink()
                and path.read_text(encoding="utf-8") == expected, "improvement log differs from rounds")
    require((out / "improvement.jsonl").read_bytes() == (submission / "improvement.jsonl").read_bytes(),
            "submission log differs from training log")


def _resume(path, i, date, counts, config, history, previous):
    locked = path.parent.parent / "selections" / path.name
    require(locked.is_file() and not locked.is_symlink(), "missing pre-play selection lock")
    record = read(path)
    require(isinstance(record, dict) and isinstance(record.get("content"), dict)
            and "digest" in record, "damaged checkpoint")
    commitment = read(locked)
    require(isinstance(commitment, dict), "invalid pre-play selection lock")
    result = checkpoint(record, i, date, counts, config, history=history, commitment=commitment,
                        previous=previous)
    history.extend(record["content"]["contributions"])
    return result


def train(config, data, out, submission, *, official=False):
    manifest = _training_inputs(config, data, out, submission, official)
    path = out / "manifest.json"
    manifest["started"] = read(path)["started"] if path.exists() else now()
    manifest = sealed(manifest)
    lock(path, manifest)
    complete = (out / "frozen.json").exists()
    require(complete or not any((out / key).exists() for key in
            ("improvement.jsonl", "evaluation.json", "choices", "evaluation")),
            "missing frozen training state")
    counts, logs, history = {}, [], []
    for i, date in enumerate(config.training, 1):
        previous = logs[-1]["explanation"]["expectation"] if logs else None
        path = out / "rounds" / f"{i}.json"
        if not path.exists():
            require(not complete and not any((out / folder / f"{j}.json").exists()
                    for folder in ("rounds", "selections") for j in range(i+1, 6)),
                    "missing earlier checkpoint")
            start = perf_counter()
            pool, candidates, boards, stats = prepare(config, date, data, generation_state=counts)
            if official:
                snapshot = data / f"{date}.json"
                require(sha256(snapshot.read_bytes()).hexdigest() == manifest["snapshots"][date],
                        "training snapshot changed before play")
            comparison = compare_selectors(boards, candidates, counts, history=history)
            selection = comparison["selection"]
            board = boards[selection["selected"]]
            ranking = comparison["ranking"]
            commitment = _commitment(i, date, stats, comparison, previous)
            lock(out / "selections" / path.name, commitment)
            prior = profile(counts, board, stats["support"])
            plan = _crossings(board, stats["support"], prior, counts, ranking[0])
            result, observations = _observed_trial(board, pool, f"round-{i}", date)
            after, readers, changes, report = update(counts, board, observations, plan)
            updated = profile(after, board, stats["support"])
            refs = contributions(i, board, observations, report, plan=plan)
            log = _round_log(i, date, now(), counts, after, readers, changes,
                             sessions=observations, prior=prior, updated=updated, plan=plan,
                             report=report, refs=refs, previous=previous, comparison=comparison,
                             search=stats, candidates=candidates, boards=boards)
            content = result | dict(log=log, search=stats, before=counts, after=after,
                                   crossings=dict(plan=plan, observed=report),
                                   accessibility=dict(version=RULE, before=prior, after=updated),
                                   observations=[asdict(s) for s in observations],
                                   contributions=refs,
                                   ranking=ranking, initial_ranking=comparison["initial_ranking"],
                                   evidence=comparison["evidence"],
                                   styles=[e.style for e in board.entries],
                                   elapsed_seconds=round(perf_counter()-start, 4))
            record = dict(content=content, digest=digest(content))
            checkpoint(record, i, date, counts, config, history=history,
                       commitment=commitment, previous=previous)
            write(path, record)
        counts, log = _resume(path, i, date, counts, config, history, previous)
        logs.append(log)
    current = fingerprint(config, data, config.training)
    require(manifest == sealed(dict(current, kind=manifest["kind"], started=manifest["started"])),
            "training inputs changed before freeze")
    lock(out / "frozen.json", _frozen(out, manifest, counts, logs))
    _logs(out, submission, logs, restore=True)
    return [dict(round=x["round"], scores={k: v["solved"] for k, v in x["readers"].items()},
                 changed=x["selection"]["changed"]) for x in logs]


def verify_training(config, data, out, submission, *, official=False):
    """Read-only checkpoint replay. No evaluation inputs or player calls."""
    current = _training_inputs(config, data, out, submission, official, verify=True)
    manifest = read(out / "manifest.json")
    require(manifest == sealed(dict(current, started=manifest["started"])),
            "training inputs changed")
    counts, logs, history = {}, [], []
    for i, date in enumerate(config.training, 1):
        previous = logs[-1]["explanation"]["expectation"] if logs else None
        counts, log = _resume(out / "rounds" / f"{i}.json", i, date, counts, config, history, previous)
        logs.append(log)
    frozen = read(out / "frozen.json")
    require(frozen == _frozen(out, manifest, counts, logs), "state mismatch")
    _logs(out, submission, logs)
    return frozen, history


def _choice(date, generator, boards, candidates, search, frozen, history):
    comparison = compare_selectors(boards, candidates, frozen["learned"], history=history)
    first, second = ARMS[generator]
    ranks = {first: comparison["initial_ranking"], second: comparison["ranking"]}
    ids = {arm: ranking[0]["id"] for arm, ranking in ranks.items()}
    require(comparison["selection"]["pool_digest"] == search["pool_digest"], "wrong ranked pool")
    return dict(date=date, generator=generator, ids=ids, search=search,
                ranks=ranks, selection=comparison["selection"], evidence=comparison["evidence"])


def _lock_choices(config, data, out, frozen, history):
    # Pin all dates before any search. A partial preparation can resume with the same inputs.
    path = out / "evaluation.json"
    locked = path.exists()
    directory = out / "choices"
    inputs = fingerprint(config, data, config.evaluation) | dict(training=digest(frozen))
    require(locked or not (directory / "commit.json").exists(), "missing evaluation manifest")
    require(locked or not any((out / k).exists() for k in ("evaluation", "comparison.json", "audit")),
            "missing evaluation manifest after scoring")
    if locked:
        manifest = verified(path)
        require(manifest.get("inputs") == inputs, "evaluation inputs changed")
    inputs_path = directory / "inputs.json"
    require(inputs_path.exists() or not (locked or any(directory.glob("*.json"))),
            "missing evaluation input lock")
    lock(inputs_path, inputs)
    plan, evidence = {}, {}
    for i, date in enumerate(config.evaluation, 1):
        pools, choices = {}, {}
        for generator in ARMS:
            target = directory / f"{i}-{generator}.json"
            state = frozen[generator]
            if target.exists() or locked:
                saved = verified(target)
                search = saved["search"]
                boards, candidates = verify_search(search, state,
                    search["generation"]["candidate_layouts"], config)
            else:
                _, candidates, boards, search = prepare(config, date, data, generation_state=state)
            choice = _choice(date, generator, boards, candidates, search, frozen, history)
            lock(target, sealed(choice))
            pools[generator] = boards
            choices[generator] = choice
        audit = samples(pools, f"{config.seed}/{date}")
        plan[date] = {}
        for name, record in choices.items():
            stats = record["search"]
            plan[date][name] = dict(lock=digest(record), pool=stats["pool_digest"],
                                    ids=record["ids"], audit=audit[name], layouts=stats["layouts"],
                                    placements=stats["placements"], budget=config.search_budget)
        evidence[date] = pools, choices

    require(inputs == fingerprint(config, data, config.evaluation) | dict(training=digest(frozen)),
            "inputs changed while preparing evaluation")
    # This is the commit point for all six pools, twelve choices and both censuses.
    expected = dict(inputs=inputs, dates=plan, locked=manifest["locked"] if locked else now())
    lock(path, sealed(expected))
    require(verified(path) == expected, "incomplete evaluation manifest")
    for i, date in enumerate(config.evaluation, 1):
        for name in ARMS:
            require(digest(verified(directory / f"{i}-{name}.json")) == plan[date][name]["lock"],
                    "changed choice lock")
    lock(directory / "commit.json", dict(manifest=digest(expected)))
    return expected, evidence


def _score(config, data, out, submission, manifest, evidence):
    days, finals = {}, []
    for i, date in enumerate(config.evaluation, 1):
        pool, _ = load_pool(date, data)
        boards, choices = evidence[date]
        days[date] = {}
        for generator, arms in ARMS.items():
            for arm in arms:
                key = manifest["dates"][date][generator]["ids"][arm]
                board = boards[generator][key]
                name = f"final-{i}" if arm == "D" else f"{arm}-{i}"
                path = out / "evaluation" / f"{name}.json"
                if path.exists():
                    result = verified(path)
                else:
                    result = trial(board, pool, name, date)
                    lock(path, sealed(result))
                puzzle = result["puzzle"]
                validate_round(puzzle)
                require(puzzle == export(board, name, date, puzzle["plays"]), "choice differs from lock")
                winner = choices[generator]["ranks"][arm][0]
                days[date][arm] = dict(candidate=key, visible=visible(board),
                                       pool=manifest["dates"][date][generator]["pool"],
                                       predicted=winner["predicted"], plays=puzzle["plays"])
                if arm == "D":
                    finals.append(puzzle)
    comparison = compare(days)
    lock(out / "comparison.json", comparison)
    for puzzle in finals:
        lock(submission / (puzzle["puzzle_id"] + ".json"), puzzle)
    return comparison


def _audit(config, data, out, manifest, evidence):
    """Read only locked IDs and news. No training state, selector or delivery path."""
    days = {}
    for i, date in enumerate(config.evaluation, 1):
        pool, _ = load_pool(date, data)
        boards, _ = evidence[date]
        days[date] = {}
        for generator in ARMS:
            path = out / "audit" / f"{i}-{generator}.json"
            ids = manifest["dates"][date][generator]["audit"]["ids"]
            if path.exists():
                rows = verified(path)
                require(sorted(rows) == ids, "audit IDs differ from lock")
            else:
                rows = {}
                for key in ids:
                    board = boards[generator][key]
                    plays, _ = play_all(board, sessions(pool))
                    validate_round(export(board, f"audit-{i}", date, plays))
                    rows[key] = flags(plays) | dict(readers={
                        p["persona"]: dict(solved=p["words_solved"], quit=p["gave_up"]) for p in plays})
                lock(path, sealed(rows))
            days[date][generator] = rows
    report = audit_summary(days)
    for date, row in report["dates"].items():
        for generator in ARMS:
            entry = manifest["dates"][date][generator]
            row[generator].update({k: v for k, v in entry["audit"].items() if k != "ids"})
            row[generator].update({k: entry[k] for k in ("placements", "budget", "layouts")})
    lock(out / "pool-audit.json", report)


def evaluate(config, data, out, submission, submission_date, *, lock_only=False):
    require(submission_date == config.submission, "submission day differs from the locked split")
    frozen, history = verify_training(config, data, out, submission)
    manifest, evidence = _lock_choices(config, data, out, frozen, history)
    if lock_only:
        return manifest["dates"]
    comparison = _score(config, data, out, submission, manifest, evidence)
    _audit(config, data, out, manifest, evidence)
    require(frozen == read(out / "frozen.json"), "training state changed")
    return comparison
