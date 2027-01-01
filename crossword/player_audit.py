"""Trusted, development-only replay. Nothing here participates in selection or training."""
from collections import Counter
from dataclasses import asdict, replace
from html import escape
from time import perf_counter

from .contracts import LIMITS
from .engine import build, export
from .game import play, sessions
from .player.reader import FullStory, remember, view
from .player.solver import PASSAGES, suggest, concepts
from .player.strategy import THRESHOLD, CLOSE, PENCIL_LIMIT, pencil
from .player.vocabulary import DEFINITIONS
from .runner import fingerprint, now, write
from .validation import require, validate


def isolated_replay(board, pool, persona, memory, original):
    """Change every forbidden body and all metadata, keeping the allowed news fixed."""
    interest = persona.removesuffix("_fan")
    changed = [replace(a, url="redacted", published_at="redacted",
                       body=a.body if a.topic == interest else f"Confidential Quelmar {i}")
               for i, a in enumerate(reversed(pool))]
    packet = view(pool, persona)
    require(packet == view(changed, persona), "hidden facts changed projected news")
    other = remember(changed, persona)
    require(memory == other, "hidden facts changed recall")
    require(original == play(board, other, persona), "hidden facts changed play")
    full = sum(isinstance(story, FullStory) for story in packet)
    return dict(full_articles=full, hidden_bodies=len(packet) - full)


def evidence(choice, memory, projected, pattern):
    """Verify the origin of every displayed candidate against the allowed packet."""
    word = choice["word"]
    source = choice["source"]
    if source == "crossings":
        require(word == pattern and "." not in pattern, "unconfirmed transcription")
        return "confirmed letters"
    if source == "vocabulary":
        require(word in DEFINITIONS, "unknown dictionary entry")
        return "shared vocabulary"
    require(type(source) is int and source in projected, "unknown source")
    number = choice["sentence"]
    require(number == 0 or isinstance(projected[source], FullStory), "forbidden body")
    note = next((f for f in memory.facts if (f.source, f.sentence) == (source, number)), None)
    require(note is not None and word.lower() in note.terms, "word absent from recalled note")
    if choice.get("association"):
        require(choice["association"] in note.pairs, "unsupported name association")
    if choice.get("role"):
        triple = (*choice["association"], choice["role"])
        require(triple in note.participants, "unverified participant")
    if choice.get("headline_cues"):
        headline = next(n for n in memory.facts if n.source == source and not n.sentence)
        require(set(choice["headline_cues"]) <= concepts(headline.terms) | set(headline.tags),
                "invalid contextual cue")
    return f"headline {source}" if not number else f"article {source}, sentence {number}"


def explain_moves(board, pool, memory, trace):
    """Hold the attempted slot and prior feedback fixed. Re-score without one input."""
    persona = memory.persona
    projected = {s.id: s for s in view(pool, persona)}
    headlines = replace(memory, facts=tuple(f for f in memory.facts if not f.sentence))
    clues = {s.id: s.clue for s in board.slots}
    solved, rejected = set(), {}
    events = []
    for move in trace:
        key, guess = move["word"], move["guess"]
        pattern = move["pattern"]
        blocked = solved | rejected.get(key, set())

        def probe(knowledge, letters):
            _, options = suggest(clues[key], letters, knowledge, blocked)
            return options[0]["word"] if options else ""

        require(probe(memory, pattern) == guess, "decision does not replay")
        origins = [evidence(c, memory, projected, pattern) for c in move["candidates"]]
        tentative = {}
        for deferred in move["deferred"]:
            slot = deferred["word"]
            banned = solved | rejected.get(slot, set())
            _, options = suggest(clues[slot], deferred["pattern"], memory, banned)
            require(pencil(options) == deferred["pencil"], "tentative answers do not replay")
            tentative[slot] = [evidence(c, memory, projected, deferred["pattern"])
                               for c in options[:len(deferred["pencil"])]]
        without_letters = probe(memory, "." * len(pattern))
        without_body = probe(headlines, pattern)
        events.append(dict(move, clue=clues[key], origins=origins, tentative_origins=tentative,
                           without_letters=without_letters, headlines_only=without_body))
        if move["correct"]:
            solved.add(guess)
        else:
            rejected.setdefault(key, set()).add(guess)
    return events


def audit_board(board, pool):
    """This function receives one already-selected puzzle. It cannot replace it."""
    pools = sessions(pool)
    plays, reports = [], {}
    for name in LIMITS:
        memory = pools[name]
        result, trace = play(board, memory, name)
        isolated_replay(board, pool, name, memory, (result, trace))
        events = explain_moves(board, pool, memory, trace)
        permitted = view(pool, name)
        reports[name] = dict(
            sources=[dict(id=s.id, title=s.title, full=isinstance(s, FullStory)) for s in permitted],
            full_articles=sum(isinstance(s, FullStory) for s in permitted),
            notes=[asdict(n) for n in memory.facts],
            hidden_swap_identical=True,
            changed_without_letters=sum(e["guess"] != e["without_letters"] for e in events),
            changed_without_body=sum(e["guess"] != e["headlines_only"] for e in events),
            outcomes=dict(Counter("correct" if e["correct"] else "wrong" if e["guess"] else "blank"
                                  for e in events)),
            events=events)
        plays.append(result)
    return plays, reports


def render_event(event):
    status = "Correct" if event["correct"] else "Wrong" if event["guess"] else "Blank"
    word = event["guess"] or "—"
    routes = []
    for link in event["opportunities"]:
        options = ", ".join(link["alternatives"])
        routes.append(f'<p>Could separate {options} at letter {link["position"]} of '
                      f'{link["target"]}.</p>')
    plans = [f'{m["word"]} · {", ".join(m["pencil"])}' for m in event["deferred"] if m["pencil"]]
    guesses = []
    for choice, origin in zip(event["candidates"], event["origins"], strict=True):
        cues = ", ".join(choice["cues"]) or "all letters filled"
        guesses.append(f'<li><b>{choice["word"]}</b> · {choice["score"]:.3f} · {origin}'
                       f'<br><small>{escape(choice["recall"])} · {escape(cues)}</small></li>')
    return f"""<details><summary><b>{event['word']}</b> &nbsp; {escape(event['clue'])}
    <br><code>{event['pattern']}</code> → <strong>{word}</strong> · {status}
    · streak {event['streak']}</summary>
    <p><b>{escape(event["strategy"].capitalize())}</b> · {escape(event['reason'])} · confidence {event['confidence']:.3f}
    · deferred {len(event['deferred'])}</p>
    <ul>{''.join(guesses) or '<li>No supported candidate</li>'}</ul>
    <p>With letters hidden <b>{event['without_letters'] or 'blank'}</b><br>
    With headlines only <b>{event['headlines_only'] or 'blank'}</b></p></details>"""


def render(date, plays, reports):
    sections = []
    for result in plays:
        name = result["persona"]
        report = reports[name]
        sources = "".join(f'<li>{"Full" if src["full"] else "Headline"} · {escape(src["title"])}</li>'
                          for src in report["sources"])
        ending = "Miss limit" if result["gave_up"] else "All solved" if result["words_solved"] == 8 else "Exhausted"
        sections.append(f"""<article><h2>{name.replace('_',' ').title()}</h2>
        <strong>{result['words_solved']} of 8 solved</strong> · {ending}
        <p>{len(report['sources'])} headlines · {report['full_articles']} full articles
        · stops at {LIMITS[name]} misses in a row</p>
        <details><summary>What this reader could see</summary><ol>{sources}</ol></details>
        {''.join(render_event(e) for e in report['events'])}</article>""")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>How the readers played</title><style>
    *{{box-sizing:border-box}}body{{background:#f8f6f1;color:#142d32;font:16px/1.5 system-ui;margin:4vw}}
    h1,h2{{font-family:Georgia,serif}}h1{{font-size:2.5rem;margin:0}}
    section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(310px,100%),1fr));gap:24px}}
    article{{border-top:3px solid #29675c}}summary{{cursor:pointer;padding:12px 0}}
    details{{border-bottom:1px solid #bac9c1}}details[open]{{padding:0 12px;background:white}}
    small,code{{color:#29675c}}code{{letter-spacing:2px}}strong{{color:#914221}}
    p{{max-width:78ch}}li{{margin-bottom:8px}}</style>
    <main><small>PRIVATE DEVELOPMENT REPLAY · {date}</small><h1>What made the difference?</h1>
    <p>Open any move to see its evidence and two comparisons. Each comparison keeps the
    clue and earlier decisions fixed. Confidence ranks guesses and does not measure probability.</p>
    <p>Replacing inaccessible articles and reversing the news order left all three histories unchanged.</p>
    <section>{''.join(sections)}</section></main></html>"""


def run(config, data, out):
    start = perf_counter()
    date = config.development
    board, pool, search = build(config, date, data, {})
    plays, reports = audit_board(board, pool)
    puzzle = export(board, "player-development", date, plays)
    validate(puzzle)
    locked = fingerprint(config, data, [date])
    manifest = dict(locked, timestamp=now(), selection=search["ranking"][0]["id"],
                    threshold=THRESHOLD, passages=PASSAGES, limits=LIMITS,
                    pencil_gap=CLOSE, pencil_limit=PENCIL_LIMIT,
                    method="associative recall, tentative crossings and supported risk",
                    limits_of_simulation=["perfect feedback", "bounded notes", "fixed vocabulary",
                                          "one retry", "no human calibration"])
    write(out / "manifest.json", manifest)
    write(out / "puzzle.json", puzzle)
    write(out / "trace.json", reports)
    (out / "review.html").write_text(render(date, plays, reports), encoding="utf-8")
    return dict(date=date, review=str(out / "review.html"), fingerprint=locked["player"],
                seconds=round(perf_counter()-start, 3),
                readers={p: {k: v for k, v in report.items() if k not in {"notes", "events", "sources"}}
                         for p, report in reports.items()})
