"""Explain verified training rounds. Nothing here chooses a puzzle or updates the policy."""
from math import fsum

from .creator.crossings import project
from .creator.features import features, warning_pattern
from .creator.select import digest
from .learning import VIEWS
from .creator.wording import distance


def observations(session, predicted):
    """Keep missing evidence separate from an attempted failure, even after a quit."""
    solved = session.summary()["solved"]
    runs = []
    for a in session.attempts:
        if a.streak == 2:
            runs.append([a.turn-1, a.turn])
        elif a.streak > 2:
            runs[-1].append(a.turn)
    return dict(solved=solved, predicted=predicted, error=solved-predicted, stop=session.stop,
                blank_turns=[a.turn for a in session.attempts if a.outcome == "blank"],
                wrong_turns=[a.turn for a in session.attempts if a.outcome == "wrong"],
                miss_runs=runs, unobserved=[w.word for w in session.words if w.solved is None],
                unresolved={w.word: list(w.turns) for w in session.words if w.solved is False})


def diagnosis(facts, warnings):
    """A score band is observable. Why a reader missed a word remains uncertain."""
    result = {}
    for reader, row in facts.items():
        solved = row["solved"]
        possible = [w["word"] for w in warnings if w["plausible"] and reader in w["turns"]]
        gaps = [key for key in row["unresolved"] if key not in possible]
        result[reader] = dict(
            difficulty="too_easy" if solved > 6 else "too_hard" if solved < 5 else "in_band",
            possible_knowledge_or_clue_gaps=gaps, plausible_ambiguity=sorted(set(possible)),
            concentrated_misses=bool(row["miss_runs"]))
    return result


def _lesson(focus, prior, updated, plan, report, contributions):
    """Illustrate the largest base change among entries this reader actually attempted."""
    reader = focus.persona
    attempted = [w for w in focus.words if w.solved is not None]

    def shift(word):
        key = f"{reader}/{word.word}"
        return abs(updated[key]["base"] - prior[key]["base"])

    word = max(attempted, key=shift)
    key = f"{reader}/{word.word}"
    old, new = prior[key], updated[key]
    links = []
    for r in contributions:
        views = [field for field in VIEWS
                 if r[field] is not None and r[field] == new[field]["key"]]
        if views:
            links.append(dict(reader=r["reader"], word=r["word"], turns=r["turns"],
                              success=r["success"], views=views))
    base = {w.word: updated[f"{reader}/{w.word}"]["base"] for w in focus.words}
    after = project(plan["edges"], base, report["after"]["coefficient"])
    return dict(reader=reader, word=word.word, turns=list(word.turns), success=word.solved,
                before=old, after=new, contributing_attempts=links,
                coefficient_before=plan["coefficient"], coefficient_after=report["after"]["coefficient"],
                original_forecast=fsum(x["q"] for x in plan["projection"][reader].values()),
                same_board_rescored=fsum(x["q"] for x in after.values()))


def _expectation(number, lesson, solved, warnings):
    score = round(lesson["same_board_rescored"], 12)
    direction = "higher" if score < 5 else "lower" if score > 6 else "in_band"
    condition = ("within the target of five or six solves" if direction == "in_band" else
                 f"{direction} and closer to target than the initial choice under the same estimates")
    name = lesson["reader"].replace("_", " ")
    patterns = sorted({w["pattern"] for w in warnings})
    text = f"The next forecast for the {name} is expected to be {condition}."
    if patterns:
        text += " The guided search should keep identifying details on similar clues."
    if number == 5:
        text += " Training ends here, so this expectation will remain untested."
    matching = [ref for ref in lesson["contributing_attempts"]
                if ref["reader"] == lesson["reader"] and "group" in ref["views"]]
    return dict(group_play=dict(solved=sum(r["success"] for r in matching), attempted=len(matching)),
                round=number, status="untested_final" if number == 5 else "pending",
                stage="selection", reader=lesson["reader"], solved=solved, direction=direction,
                group=lesson["after"]["group"]["key"], wording_cautions=patterns, text=text)


def selection_check(previous, comparison):
    """Test a fixed prediction against every eligible score, without playing an alternative."""
    name, direction = previous["reader"], previous["direction"]
    decision = comparison["selection"]
    original = decision["original_choice_rescored"]
    reference = round(original["predicted"][name], 12)

    def matches(row):
        value = round(row["predicted"][name], 12)
        if direction == "in_band":
            return distance(value) == 0
        toward = value < reference if direction == "lower" else value > reference
        return toward and distance(value) < distance(reference)

    options = sum(matches(row) for row in comparison["ranking"])
    winner = decision["current"]["winner"]
    status = "appeared" if matches(winner) else "missed" if options else "unavailable"
    return dict(status=status, matching_options=options, candidates=decision["candidates"],
                direction=direction, choice=decision["status"], initial_rescored=original["predicted"][name],
                selected=winner["predicted"][name])


def wording_check(patterns, rendering, candidates):
    """Check for opportunities independently of whether the guide recorded a warning."""
    if not patterns:
        return {}
    lookup = {(e.article.url, e.answer, e.clue): warning_pattern(e) for e in candidates}
    matching = [{lookup[p["url"], p["answer"], p[k]] for k in ("direct", "indirect")}
                for p in rendering["pairs"]]
    result = {}
    for pattern in patterns:
        edits = [edit for plan in rendering["decisions"].values() if not plan.get("neutral")
                 for edit in plan.get("edits", []) if pattern in matching[edit["pair"]]]
        retained = sum(e.get("skipped") == "retain_context" and pattern in e["warnings"]
                       for e in edits)
        status = "unavailable" if not edits else "appeared" if retained == len(edits) else "missed"
        result[pattern] = dict(status=status, guided_edits=len(edits), retained=retained)
    return result


def _search_check(previous, generation, candidates, boards, decision):
    reader, group = previous["reader"], previous["group"]
    # Placement counts refer to direct source facts. Wording is chosen later.
    eligible = {(e.article.url, e.answer) for e in candidates if features(e, reader).group == group}
    guided = generation["arms"]["guided"]
    counts = [n for fact, n in zip(generation["bank"], guided["attempts_by_fact"], strict=True)
              if (fact["url"], fact["answer"]) in eligible]

    def slots(key):
        b = boards[key]
        return [s.id for s, e in zip(b.slots, b.entries, strict=True) if features(e, reader).group == group]

    return dict(group=group, matching_facts=len(counts), guided_attempts=sum(counts),
                total_guided_attempts=guided["attempts"],
                initial_slots=slots(decision["initial"]["winner"]["id"]),
                selected_slots=slots(decision["selected"]))


def follow_through(previous, facts, generation, candidates, boards, comparison):
    reader = previous["reader"]
    earlier, now = previous["solved"], facts[reader]["solved"]
    change = distance(earlier) - distance(now)
    movement = "closer" if change > 0 else "farther" if change < 0 else "same_distance"
    check = selection_check(previous, comparison)
    search = _search_check(previous, generation, candidates, boards, comparison["selection"])
    wording = wording_check(previous["wording_cautions"], generation["rendering"], candidates)
    selected = search["selected_slots"]
    seen = [key for key in selected if key not in facts[reader]["unobserved"]]
    solved = [key for key in seen if key not in facts[reader]["unresolved"]]
    group_play = dict(previous=previous["group_play"], current=dict(solved=len(solved), attempted=len(seen)),
                      comparable=bool(seen))
    sentences = {"appeared": "The forecast met the prior expectation.",
                 "missed": "A matching option existed, but the shared choice missed the expectation.",
                 "unavailable": "No retained option met the expectation."}
    choice = {"changed": "The selectors chose different boards.",
              "unchanged": "Both selectors chose the same board.",
              "single_option": "Only one board was available."}
    text = (f'{sentences[check["status"]]} '
            f'{check["matching_options"]} of {check["candidates"]} options matched. '
            f'{choice[check["choice"]]} The {reader.replace("_", " ")} solved {earlier} and '
            f'then {now} on different dates.')
    if wording:
        if all(v["status"] == "unavailable" for v in wording.values()):
            text += " No matching guided clue edit was available."
        elif any(v["status"] == "missed" for v in wording.values()):
            text += " At least one matching edit missed the context warning."
        else:
            text += " Guided wording kept context wherever a matching edit was available."
    return dict(round=previous["round"], expectation_digest=digest(previous), reader=reader,
                selection=check, search=search, wording=wording, text=text, group_play=group_play,
                play=dict(previous=earlier, current=now, movement=movement,
                          distance_reduction=change, stop=facts[reader]["stop"]))


def explain_round(number, previous, *, sessions, prior, updated, plan, report, contributions,
                  comparison, generation, candidates, boards):
    """Consume only public sessions and creator evidence. Never revise an earlier record."""
    if not 1 <= number <= 5 or (number == 1 and previous is not None) or (
            number > 1 and (not previous or previous["round"] != number-1
                            or previous["status"] != "pending")):
        raise ValueError("invalid explanation sequence")
    winner = comparison["selection"]["current"]["winner"]
    predicted = winner["predicted"]
    facts = {s.persona: observations(s, predicted[s.persona]) for s in sessions}
    diagnoses = diagnosis(facts, report["warnings"])
    focus = max(sessions, key=lambda s: (distance(facts[s.persona]["solved"]), s.stop == "quit"))
    lesson = _lesson(focus, prior, updated, plan, report, contributions)
    reader = focus.persona
    score = facts[reader]["solved"]
    expectation = _expectation(number, lesson, score, report["warnings"])
    follow = (follow_through(previous, facts, generation, candidates, boards, comparison)
              if previous else None)
    note = diagnoses[reader]
    turns = " and ".join(map(str, lesson["turns"]))
    action = "solved" if lesson["success"] else "did not solve"
    label = "turn" if len(lesson["turns"]) == 1 else "turns"
    group = [r for r in lesson["contributing_attempts"] if "group" in r["views"]]
    hits = sum(r["success"] for r in group)
    name = reader.replace("_", " ")
    band = {"too_easy": "above", "too_hard": "below", "in_band": "within"}[note["difficulty"]]
    interest, exposure, style = expectation["group"].split("/")
    topic = "their own interest" if interest == "own" else "other topics"
    location = "in the headline" if exposure == "headline" else "outside the headline"
    old, new = (lesson[k]["base"] for k in ("before", "after"))
    estimate = (f'The pooled estimate stayed at {old:.3f} to three decimals.'
                if round(old, 3) == round(new, 3) else
                f'The pooled estimate went from {old:.3f} to {new:.3f}.')
    summary = (f'The {name} solved {score}/8, {band} target, against a forecast of '
               f'{predicted[reader]:.2f}. The estimated chance of five or six solves was '
               f'{winner["risk"][reader]["band"]:.0%}, with a {winner["risk"][reader]["quit"]:.0%} '
               f'chance of quitting. The reader {action} {lesson["word"]} ({label} {turns}). '
               f'Across readers, {hits} of {len(group)} attempted {style} clues about {topic} '
               f'with the answer {location} were solved. {estimate} '
               f'The updated model predicts {lesson["same_board_rescored"]:.2f} solves on this board.')
    if facts[reader]["stop"] == "quit":
        streak = len(facts[reader]["miss_runs"][-1])
        summary += f" The reader stopped after {streak} consecutive misses."
    if note["plausible_ambiguity"]:
        summary += " A repeated wrong answer fits a competing interpretation."
    elif report["warnings"]:
        summary += " Repeated wrong answers warrant a clue review."
    return dict(summary=summary, observed=facts, diagnosis=diagnoses, update=lesson,
                expectation=expectation, follow_through=follow)
