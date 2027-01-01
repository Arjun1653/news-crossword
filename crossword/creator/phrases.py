"""Compose a definition with a matching news phrase.

Only use captures from the same headline. Phrases identify the event without
guessing an outcome or transferring a measurement from one fact to another.
"""
import re

# Each rule binds its context locally. Lowercase matches are case-insensitive.
# Use a capture for a variable amount, year or other distinguishing fact.
PHRASES = {
    "deal": [(r"([£€$][\d.]+(?:bn|m)?) deal", "{1} agreement involving {0}"),
             (r"deal to take", "Agreement to bring a new recruit to {0}")],
    "profit": [(r"profit warning", "Earnings at the heart of a warning from {0}")],
    "pay": [(r"raises (\w+) pay and bonuses", "What {0} raised for its {1}s, besides bonuses")],
    "growth": [(r"wage growth", "Expansion in {0} wages")],
    "car": [(r"car (finance|production|sales)", "Four-wheeler in the {0} {1} report")],
    "scheme": [(r"compensation scheme", "Plan for compensation in the {0} report")],
    "data": [(r"cyber-attack", "Digital information in the {0} cyber-attack report")],
    "hackers": [(r"hackers access", "Cyber intruders who accessed {0} records")],
    "fuel": [(r"fossil fuel", "What coal and oil provide in {0}’s forecast")],
    "demand": [(r"fuel demand", "Appetite for fuel in {0}’s forecast")],
    "prices": [(r"menu prices", "Figures next to dishes on {0} menus")],
    "grid": [(r"grid operator", "Electricity network run by the operator in {0}")],
    "bonuses": [(r"scrap bonuses for bosses", "Extra payments being cut for bosses in {0}")],
    "accounts": [(r"prevents .+ accessing customer accounts", "Customer records whose access {0} restricted")],
    "jobs": [(r"saving ([\d,]+) jobs", "What the sale of {0} saved, all {1} of them")],
    "court": [(r"court rules", "Where a judge would deliver the {0} ruling")],
    "water": [(r"water companies", "What the utilities in {0}’s proposal supply")],
    "energy": [(r"energy costs", "Power for heating and lighting in {0}’s cost debate")],
    "retail": [(r"retail (sales|spending)", "Kind of {1} measured at the shops in {0}")],
    "sales": [(r"retail sales", "What shopkeepers tally at the till in {0}")],
    "website": [(r"scam website", "Online destination of the scam link on {0}")],
    "shopping": [(r"weekend[’']? shopping", "Weekend buying spree ahead of {0}")],
    "housing": [(r"office sites to be converted into social housing", "Homes planned for former {0} offices, after “social”")],
    "office": [(r"office sites", "Workplace once used by desk staff at {0}")],
    "chargers": [(r"EV chargers", "Devices that top up electric vehicles in the {0}")],
    "fraud": [(r"fraud investigation", "Type of deception under investigation at {0}")],
    "drivers": [(r"underpayment of drivers", "Workers at the wheel in the {0} pay dispute")],
    "fines": [(r"pay all of its fines", "Penalties {0} would pay in full under the plan")],
    "brand": [(r"(\w+) brand sold", "Trade name associated with {0}’s {1}")],
    "final": [(r"leaves ([\w ]{3,28}) final", "Title decider that {0} left in the {1}"),
              (r"chaotic final", "Chaotic title decider featuring {0}")],
    "injury": [(r"apparent (\w+) injury", "Apparent setback to {0}’s {1}")],
    "title": [(r"(\w+ \w+) title", "Championship at stake in the {1} final featuring {0}")],
    "rules": [(r"financial rules", "Financial regulations questioned by {0}")],
    "speed": [(r"speed and accuracy", "Quickness weighed against accuracy in the {0} debate")],
    "training": [(r"training ground", "Squad practice at {0}")],
    "ground": [(r"training ground", "Site where {0} players train")],
    "council": [(r"council members", "Governing assembly within {0}")],
    "cup": [(r"(\w+) Cup", "Trophy following “{1}” in the report on {0}")],
    "coach": [(r"head coach", "Team trainer following “head” in the {0} report")],
    "league": [(r"Premier League", "Division following “Premier” in the {0} report")],
    "trophies": [(r"targets trophies", "Silverware in {0}’s sights")],
    "playoffs": [(r"(\w+) playoffs", "Knockout matches in the {1} report on {0}")],
    "niece": [(r"estranged .*?niece", "Estranged daughter of a sibling sought in “{0}”")],
    "role": [(r"starring role at (\d+)", "Starring part for {0} at {1}")],
    "trailer": [(r"first trailer", "First preview for the new “{0}” film")],
    "films": [(r"best (\w+) films of (\d{4})", "Big-screen works on the {1} best-of list for {2}"),
              (r"new ([\w ]{3,38}) films", "Big-screen releases in the {1} franchises")],
    "albums": [(r"best albums of (\d+)", "Records on the {1} best-of list featuring {0}")],
}


def render(term, title, cues, definition):
    subject = cues[0]
    if re.search(r"\b(?:may|might|could|denies|if|unlikely|not|never|alleged)\b|\?", title, re.I):
        return f"{definition} ({', '.join(cues[:2])})"
    for pattern, template in PHRASES.get(term, ()):
        match = re.search(rf"\b{pattern}\b" if not pattern.startswith("(") else pattern,
                          title, re.I)
        if match:
            return template.format(subject, *match.groups())
    return f"{definition} ({', '.join(cues[:2])})"
