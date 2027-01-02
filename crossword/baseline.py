"""One development choice with fresh readers. No training, evaluation or state writes."""
from time import perf_counter

from . import recovery, runner
from .contracts import LIMITS
from .creator.select import digest
from .engine import build
from .freeze import DEVELOPMENT, SEED
from .game import sessions
from .learning import profile
from .observations import observe
from .player_audit import isolated_replay
from .validation import require, validate


ARTIFACTS = ("puzzle.json", "masked.json", "trace.json")


def verified_manifest(out, inputs):
    require(out.is_dir() and {p.name for p in out.iterdir()} == {"manifest.json", *ARTIFACTS}
            and all(p.is_file() and not p.is_symlink() for p in out.iterdir()),
            "incomplete or unrelated directory. Use a fresh run ID")
    prior = runner.read(out / "manifest.json")
    require(isinstance(prior, dict) and prior.get("kind") == "development-baseline"
            and prior.get("run_id") == out.name, "wrong baseline manifest")
    require(digest(prior.get("inputs")) == digest(inputs),
            "baseline fingerprint or inputs changed. Restore them or use a fresh ID")
    checksum = prior.pop("checksum", None)
    require(checksum == digest(prior) and isinstance(prior.get("created"), str)
            and isinstance(prior.get("artifacts"), dict)
            and set(prior["artifacts"]) == set(ARTIFACTS), "baseline manifest damaged")
    for name in ARTIFACTS:
        saved = runner.read(out / name)
        require(digest(saved) == prior["artifacts"][name], f"changed baseline {name}")
        if name == "puzzle.json":
            validate(saved)
    return prior


def run(config, data, root, run_id):
    start = perf_counter()
    out = runner.run_path(root, run_id)
    date = config.development
    require(date == DEVELOPMENT and config.seed == SEED,
            f"baseline requires development day {DEVELOPMENT} and seed {SEED}")
    snapshot = data / f"{date}.json"
    require(snapshot.resolve() == snapshot.absolute(), "development snapshot must not redirect")
    inputs = runner.fingerprint(config, data, [date])
    path = out / "manifest.json"
    prior = verified_manifest(out, inputs) if out.exists() else None

    # Generate and rank before any memories exist. Only the winning board
    # reaches the referee, including during the hidden-text controls.
    board, pool, search = build(config, date, data, {})
    choice = dict(id=search["ranking"][0]["id"], pool_digest=search["pool_digest"],
                  candidates=search["candidates"], placements=search["placements"],
                  predicted=search["ranking"][0]["predicted"])
    if prior:
        require(prior.get("choice") == choice
                and digest(prior.get("selection")) == digest(search["selection"]),
                "baseline selection changed")
    plan = runner._crossings(board, search["support"], profile({}, board, search["support"]), {}, search["ranking"][0])
    result = runner.trial(board, pool, "player-development", date)
    plays = result["puzzle"]["plays"]
    observed = recovery.measure(board, observe(board, plays), plan)
    memories = sessions(pool)
    controls = {}
    for persona, play in zip(LIMITS, plays, strict=True):
        require(play["persona"] == persona, "unexpected reader order")
        original = play, result["traces"][persona]
        controls[persona] = isolated_replay(board, pool, persona, memories[persona], original)
    require(runner.fingerprint(config, data, [date]) == inputs, "inputs changed during replay")

    files = {"puzzle.json": result["puzzle"], "masked.json": result["masked"],
             "trace.json": result["traces"]}
    manifest = dict(kind="development-baseline", run_id=run_id, inputs=inputs, choice=choice,
                    initial_state={}, selection=search["selection"],
                    plays_digest=digest(plays), hidden_swaps=controls,
                    routes=dict(planned=plan["routes"], observed=observed["routes"]),
                    artifacts={name: digest(obj) for name, obj in files.items()})
    if prior:
        require(digest(prior) == digest(dict(manifest, created=prior["created"])),
                "baseline replay diverged")
    else:
        # Exclusive directory claim. A failed write leaves no completion
        # manifest and cannot be mistaken for a replay or a training run.
        out.mkdir(parents=True, exist_ok=False)
        for name, obj in files.items():
            runner.write(out / name, obj)
        manifest["created"] = runner.now()
        runner.write(path, dict(manifest, checksum=digest(manifest)))
    return dict(status="verified" if prior else "created", manifest=str(path),
                date=date, player=inputs["player"], seed=config.seed, choice=choice,
                plays_digest=manifest["plays_digest"], hidden_swaps=manifest["hidden_swaps"],
                solved={p["persona"]: p["words_solved"] for p in plays},
                seconds=round(perf_counter() - start, 3))
