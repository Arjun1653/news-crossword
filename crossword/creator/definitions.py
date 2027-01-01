"""Small editorial lexicon. Match a sense in the headline before using it.

A context expression disambiguates polysemous words. The final field names
nearby concepts for crossing estimates, never a list of permitted answers.
"""
from typing import NamedTuple


# Broad descriptions that fit more than one occupation. Restrict the
# comparison to neutral wording. Never use these to make an answer eligible.
ROLE_RIVALS = {
    "performer": (("SINGER", "DANCER"), {"stage", "show", "tour", "concert"}),
    "musician": (("PIANIST", "CELLIST"), {"orchestra", "stage", "tour", "concert"}),
}


class Sense(NamedTuple):
    definition: str
    context: str = ""
    rivals: tuple = ()


SENSES = {
    "league": Sense("Division in which teams compete", "premier|football|club"),
    "cup": Sense("Trophy that shares its name with a drinking vessel", "world|football|final|semi|carabao"),
    "final": Sense("Title-deciding match", "title|champion|cup|injury|win|beat", ("match",)),
    "coach": Sense("Person in charge of training the squad", "head coach|team"),
    "manager": Sense("Person at the helm of the team", "club|women|football|team", ("trainer",)),
    "goal": Sense("Score that crosses the line", "football|keeper|striker", ("shot",)),
    "injury": Sense("Physical setback", "leg|arm|knee|back|ankle|match", ("strain",)),
    "title": Sense("Prize for a championship win", "cup|final|champion|league", ("crown",)),
    "match": Sense("Contest between two sides", "cup|football|fans|game", ("final",)),
    "deal": Sense("Agreement between parties", r"buy|exit|transfer|sign|join|leave|take|£|€|\$", ("pact",)),
    "rules": Sense("Regulations to play by", "league|football|financial", ("codes",)),
    "team": Sense("Players on the same side", "league|coach|sport", ("side",)),
    "ground": Sense("Site of a squad’s drills", "training ground"),
    "playoffs": Sense("Knockout matches", "league|wcl|sport"),
    "trophies": Sense("Silverware a team can win", "club|coach|team"),
    "training": Sense("Practice before a match", "ground|camp", ("practice",)),
    "speed": Sense("Quickness in decision-making", "accuracy"),
    "council": Sense("Governing assembly", "members|meeting|vote"),
    "film": Sense("Big-screen feature", "cinema|movie|best|review|year", ("show",)),
    "films": Sense("Big-screen releases", "best|box office|christmas|cinema|movies|fans", ("shows",)),
    "movies": Sense("Cinema attractions", "best|box office|film|cinema"),
    "trailer": Sense("Coming attraction’s preview", "first|release|film|movie", ("preview",)),
    "albums": Sense("Collections of recorded tracks", "music|best|singer|band"),
    "music": Sense("Art made of sound and rhythm", "pop|rock|artist|song|album"),
    "biopic": Sense("Film about a real person’s life"),
    "cloning": Sense("Making a genetic or digital double", "tech|science|dna"),
    "role": Sense("Part played by an actor", "starring|actor|film|movie", ("part",)),
    "niece": Sense("A sibling’s daughter", "search|family|sister|brother"),
    "sequel": Sense("Follow-up film", "release|review|film|movie"),
    "revenge": Sense("Payback for a wrong", "review|movie|film"),
    "actor": Sense("Performer on stage or screen", "role|film|movie|star"),
    "growth": Sense("Increase in size or value", "economic|wage|gdp|sales|market"),
    "profit": Sense("Money left after costs", "quarterly|warning|annual|bank|loss", ("income",)),
    "profits": Sense("Gains after expenses", "warning|annual|quarter|bank", ("returns",)),
    "bonuses": Sense("Extra payments on top of salaries", "pay|banker|staff|bosses|executive"),
    "pay": Sense("Money earned at work", "banker|workers|wage|staff|bosses"),
    "wage": Sense("Worker’s rate of pay", "growth|minimum", ("rate",)),
    "retail": Sense("Selling directly to consumers", "spending|sales"),
    "spending": Sense("Money going out", "retail|consumer|public|cuts", ("expenses",)),
    "prices": Sense("Amounts customers are charged", "customers|menu|shop|cut|freeze"),
    "housing": Sense("Homes for people to live in", "social|market|rent|affordable"),
    "office": Sense("White-collar workplace", "sites|space|building|workers"),
    "chargers": Sense("Devices that replenish batteries", "ev|electric|car|phone"),
    "demand": Sense("Buyers’ appetite for a product", "fuel|oil|sales|energy|production"),
    "rates": Sense("Percentages set by a central bank", "interest|central bank"),
    "interest": Sense("Cost of borrowing money", "rates|bank|mortgage"),
    "bank": Sense("Financial institution", "interest|loans|lending|deposit"),
    "shares": Sense("Units of ownership in a company", "investor|market|stock", ("stakes",)),
    "jobs": Sense("Positions on a payroll", "saving|cuts|lost|create|workers"),
    "energy": Sense("Power for heat and light", "electric|costs|bills|prices"),
    "data": Sense("Information stored digitally", "access|cyber|leak|breach|hack", ("info",)),
    "hackers": Sense("Intruders in a computer system", "cyber|data|breach"),
    "fraud": Sense("Deception for financial gain", "investigation|scam|alleged|police"),
    "accounts": Sense("Customer records", "customer accounts"),
    "website": Sense("Destination reached via a browser", "scam|link|online"),
    "scheme": Sense("Organised plan", "compensation|government|finance"),
    "court": Sense("Where a judge presides", "rules|hearing|judge|trial"),
    "water": Sense("What flows from a tap", "companies|pollution|regulator|investors|fines"),
    "fuel": Sense("What powers an engine", "fossil|petrol|diesel|demand"),
    "grid": Sense("Network carrying electricity", "operator|power|energy"),
    "drivers": Sense("Workers behind the wheel", "pay|delivery|courier"),
    "fines": Sense("Financial penalties", "pay|regulator|breach"),
    "workers": Sense("People on the payroll", "pay|warehouse|jobs", ("earners",)),
    "brand": Sense("Name under which products are sold", "sold|company|launch|fashion", ("label",)),
    "shopping": Sense("Hunting for purchases", "weekend|christmas|retail|online"),
    "car": Sense("Vehicle on four wheels", "production|finance|electric|sales"),
    "sales": Sense("Merchants’ tally at the till", "retail|shops|store|rise|fall", ("trade",)),
}
