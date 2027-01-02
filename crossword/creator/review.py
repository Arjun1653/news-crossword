"""Offline editorial proof. Private. Includes the solution and source evidence."""
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from html import escape
import json
from time import perf_counter

from ..contracts import LIMITS
from ..engine import prepare, support
from .select import alternatives
from .decision import compare_selectors


CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f8f6f1;color:#142d32;font:16px/1.5 system-ui,sans-serif}
main{max-width:1080px;margin:auto;padding:32px 5vw}
header{border-block:3px double;padding:15px 0 22px;margin-bottom:24px}
h1,h2{font:700 44px/1.08 Georgia,serif;letter-spacing:-.025em;margin:8px 0}
h2{font-size:26px;margin-top:24px}
small,.tag{font-size:12px;letter-spacing:.06em;color:#29675c;text-transform:uppercase}
section{display:grid;grid-template-columns: minmax(250px,43%) 1fr;gap:36px}
aside{position:sticky;top:24px;align-self:start}
.grid{display:grid;grid-template-columns:repeat(9,1fr);gap:1px;background:#142d32;border:2px solid #142d32}
.cell{aspect-ratio:1;position:relative;display:grid;place-items:center;font-size:clamp(14px,2.2vw,26px)}
.open{background:white}
.cell i{position:absolute;left:6%;top:1%;font:normal 10px system-ui}
.cell strong{visibility:hidden;padding-top:8%}
#key:checked~.grid strong{visibility:visible}
label,input,summary{cursor:pointer}
label{display:inline-block;margin-bottom:10px}
summary{padding:13px 0}
details{border-bottom:1px solid #bac9c1}
details[open]{padding:0 12px 14px;background:#fff}
summary::marker{color:#29675c}
summary b,mark{color:#914221}
mark{background:#f7e6cc;padding:2px 6px;font-weight:bold}
p{margin:8px 0}
a{color:#175a53;text-underline-offset:3px}
blockquote{font-family:Georgia,serif;border-left:2px solid #c9844d;margin:12px 0;padding-left:14px}
.note{font-size:14px;color:#4c6061}
footer{border-top:1px solid;margin-top:30px;padding:16px 0}
@media(max-width:720px){section{display:block}aside{position:static}.grid{max-width:400px}
h1{font-size:36px}.cell{font-size:19px}}
@media print{body{background:white}aside{position:static}label,input,footer{display:none}}
"""


def grid(board):
    starts = {(s.row-1, s.col-1): s.id[:-1] for s in board.slots}
    squares = []
    for r, row in enumerate(board.grid):
        for c, ch in enumerate(row):
            if ch == "#":
                squares.append('<div class="cell"></div>')
            else:
                number = starts.get((r, c), "")
                squares.append(f'<div class="cell open"><i>{number}</i><strong>{ch}</strong></div>')
    return "".join(squares)


def proof(board, entry, slot, candidates):
    info = support(entry)
    source = entry.article
    options = alternatives(entry, candidates)
    crossing = []
    cells = list(slot.cells())
    for other in board.slots:
        if slot == other:
            continue
        for cell in set(cells).intersection(other.cells()):
            pos = cells.index(cell)
            letter = entry.answer[pos]
            ruled_out = sorted(w for w in options if w[pos] != letter)
            impact = "no rival estimate"
            if options:
                impact = f"{len(ruled_out)}/{len(options)} possible rivals ruled out"
                if ruled_out:
                    impact += " (" + ", ".join(ruled_out) + ")"
            crossing.append(f"{other.id} gives {letter} at position {pos+1} · {impact}")
    paragraph = source.body.splitlines()[info["corroboration"]-1]
    evidence = entry.evidence if entry.evidence != source.title else paragraph
    where = info["location"]
    if where == "headline":
        where += f' and paragraph {info["corroboration"]}'
    return f"""<details>
    <summary><b>{slot.id}</b> &nbsp; {escape(slot.clue)} ({slot.length})</summary>
    <mark>{entry.answer}</mark> <small>{entry.style} · {escape(source.topic.replace('_', ' '))}</small>
    <p><a href="{escape(source.url)}" rel="noreferrer">{escape(source.title)}</a></p>
    <span class="note">{escape(source.published_at)} · {where}</span>
    <blockquote>{escape(evidence)}</blockquote>
    <p class="note">{'<br>'.join(map(escape, crossing))}</p></details>"""


def render(board, candidates, stats, date, decision=None):
    sections = []
    for direction in ("across", "down"):
        sections.append(f"<h2>{direction.title()}</h2>")
        for entry, slot in zip(board.entries, board.slots, strict=True):
            if slot.direction == direction:
                sections.append(proof(board, entry, slot, candidates))
    counts = Counter(e.article.topic for e in board.entries)
    mix = " · ".join(f"{n} {k.replace('_',' ')}" for k, n in sorted(counts.items()))
    reason = ""
    if decision:
        current = decision["current"]
        forecasts = current["winner"]["predicted"]
        numbers = " / ".join(f"{forecasts[p]:.3f}" for p in LIMITS)
        margin = current["margin"]
        if not margin:
            text = "Only one option passed the editorial checks."
        elif margin["tied"]:
            text = (f'{len(current["tied_leaders"])} boards tied for first. '
                    'The smallest stable ID decided the choice.')
        else:
            amount = margin["advantage"][margin["criterion"]]
            text = f'The winner leads by {amount:.6g} on {decision["reason"]}.'
        reason = (f'<p class="note"><b>Predicted solves</b> for sports, entertainment '
                  f'and current affairs<br>{numbers}</p><p>{escape(text)}</p>')
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="referrer" content="no-referrer">
    <title>Crossword proof · {date}</title><style>{CSS}</style>
    <main><header><small>Editor’s copy &nbsp; / &nbsp; {date} &nbsp; / &nbsp; Private</small>
    <h1>The news crossword</h1>
    {stats['articles']} articles &nbsp; / &nbsp; {stats['layouts']} layouts &nbsp; / &nbsp;
    {stats['candidates']} ranked choices</header>
    <section><aside><input id="key" type="checkbox"><label for="key">Reveal grid</label>
    <div class="grid">{grid(board)}</div><p>{escape(mix)}</p>
    {reason}<p class="note">Open a clue to check the answer, source paragraph and crossing letters.
    Rival words are estimates from the creator. This review runs without a player.</p></aside>
    <div>{''.join(sections)}</div></section>
    <footer class="note">Development proof · Initial ranking · No learning update</footer>
    </main></html>"""


def review(config, root, out):
    start = perf_counter()
    date = config.development
    _, candidates, boards, stats = prepare(config, date, root)
    comparison = compare_selectors(boards, candidates, {})
    ranking = comparison["ranking"]
    chosen = ranking[0]["id"]
    board = boards[chosen]
    decision = comparison["selection"]
    report = render(board, candidates, stats, date, decision)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{date}.html"
    trace = out / f"{date}.json"
    masked = out / f"{date}.masked.json"
    masked.write_text(json.dumps(asdict(board.masked()), indent=2), encoding="utf-8")
    info = dict(date=date, selected=chosen, pool_digest=stats["pool_digest"],
                candidates=len(boards), masked=str(masked), proof=str(path), evidence=str(trace),
                seconds=round(perf_counter()-start, 3))
    timestamp = datetime.now(timezone(timedelta(hours=5, minutes=30))).isoformat(timespec="seconds")
    trace.write_text(json.dumps(dict(info=info, timestamp=timestamp, search=stats,
                                     initial_state={}, selection=decision,
                                     selected_entries=[support(e) for e in board.entries],
                                     ranking=ranking), indent=2), encoding="utf-8")
    path.write_text(report, encoding="utf-8")
    return info
