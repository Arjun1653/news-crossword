"""Invented offline reports. No reader outcomes, answers or difficulty labels as inputs."""
from random import Random

from crossword.contracts import Config, INTERESTS
from crossword.runner import write

DEVELOPMENT = (11, 23)
VERIFICATION = (41, 53, 67)
FIRST = "Asha Cora Dana Eli Finn Grace Hope Iris Jaya Kai Lana Marco Nora Owen Paige Quinn Ravi Tessa".split()
LAST = "Ash Bell Cruz Dale Evans Frost Grant Hart Lane Mason North Park Reed Stone Taylor Vale West Young".split()
PLACES = "Alder Brook Cedar Dove Elm Fern Grove Haven Jasper Lake Maple Oak Pine River Rowan Shore Vale Willow".split()
TEAMS = "Arrows Bears Colts Eagles Foxes Hawks Kings Lions Lynx Owls Rams Reds Saints Sharks Stars Tigers Wolves".split()
WORKS = "Beacon Echo Harbor Island Mirror Orbit Pearl River Shadow Silk Sky Spark Tide Tower Trail Violet Wings".split()
DETAILS = (
    "The squad trained behind closed doors on Tuesday. Two players returned after ankle injuries, "
    "but the medical team wants another assessment before the next match. Supporters travelling by "
    "train will get an extra evening service from the stadium.",
    "The producers held a preview at a restored cinema. The cast took questions about rehearsals "
    "and working on location. A separate screening with audio description is scheduled for Sunday, "
    "followed by a short workshop for students at the local college.",
    "Residents asked for the figures to be published by district. A committee will take written "
    "comments until Friday and invite the regional auditor to its next meeting. Small businesses "
    "said they needed time to consider the effect on hiring and running costs.",
)


def reports(sequence, date, offset):
    rng = Random(f"edition/{sequence}/{date}")
    banks = (FIRST, LAST, PLACES, TEAMS, WORKS)
    if sequence in VERIFICATION:
        banks = tuple(line.split() for line in (
            "Ari Bella Caleb Drew Ella Felix Gia Hugo Isha Joel Lucy Max Neil Orla Pia Ray Sara Theo",
            "Baker Cole Diaz Ford Gray Hunt King Long Marsh Page Price Ross Shaw Snow Stark Ward Wood York",
            "Amber Bay Birch Cove Delta Dune Finch Glen Hazel Hill Kent Laurel Mill Ridge Rose Rush Sand Trent",
            "Aces Blues Crows Ducks Jets Knights Oaks Otters Pumas Rebels Rooks Seals Spurs Stags Swans Wasps",
            "Arch Bright Castle Dusk Field Fire Glass Gold Light Moon Rain Sail Sea Smoke Song Spring Wave"))
    first, last, places, teams, works = (rng.sample(items, len(items)) for items in banks)
    # Vary detail density independently of player performance. Nearby articles
    # deliberately share some named clubs, festivals and roles.
    depth = 1 + (sequence // 10 + offset) % 3
    rows = []
    for i in range(18):
        topic, j = i % 3, i // 3
        name, surname, town = first[i], last[i], places[i]
        club, other, film = teams[j], teams[6+j], works[j]
        n = 2 + (i + offset) % 7
        if topic == 0:
            if j < depth:
                title = f"{club} reach the {town} Cup semi finals"
                lead = (f"{club} secured a {n}-1 win over {other}. "
                        f"The captain {name} {surname} scored twice for {club} before the break.")
            elif j == 3:
                title = f"{surname} joins {club} as new coach"
                lead = f"New coach {name} {surname} will take charge of {club} this weekend."
            elif j == 4:
                title = f"{name} {surname} leaves {teams[0]} for {other} in £{n}m deal"
                lead = f"{name} {surname} joined {other} from {teams[0]}. The deal runs for three seasons."
            else:
                title = f"{club} beats {other} {n}-1 in the {town} Cup final"
                lead = f"{club} beat {other} to lift the trophy at the end of a close season."
        elif topic == 1:
            if j < depth:
                title = f"{film} review - a mystery on the {town} waterfront"
                lead = (f"The film by writer-director {name} {surname} opens today. "
                        f"In {film}, a missing boat changes the lives of three sisters.")
            elif j == 3:
                title = f"{name} {surname} to star in {first[0]} {last[0]} biopic"
                lead = f"{name} {surname} will play {first[0]} {last[0]} in a new biopic."
            elif j == 4:
                title = f"Best films of {date[:4]} in the region: No {n} - {film} {works[9]}"
                lead = f"The film {film} {works[9]} climbed the regional critics' list this year."
            else:
                title = f"{town} hosts the {film} music festival"
                lead = f"Organisers in {town} welcomed performers from six countries."
        else:
            if j < depth:
                title = f"{town} unveils new manufacturing plan"
                lead = (f"The minister {name} {surname} visited {town} on Monday. "
                        f"Local firms will submit proposals for the industrial district.")
            elif j == 3:
                title = f"{town} Bank leaves interest rates on hold at {n}%"
                lead = f"The board of {town} Bank voted to keep interest rates unchanged."
            elif j == 4:
                title = f"{town}'s economic growth slows amid weak consumer spending"
                lead = f"Figures for {town} showed slower growth after a fall in spending."
            else:
                title = f"{town} raises staff pay and bonuses after {n}% rise in annual profit"
                lead = f"The board of {town} approved higher pay and bonuses after profit rose."
        body = (f"{lead}\n{DETAILS[topic]}\n"
                f"At a briefing in {town}, organisers released a schedule covering the next {n} weeks. "
                f"The first session at the {places[(i+3)%18]} centre drew {85+7*i} visitors, including "
                f"a group from {places[(i+6)%18]}. A further {12+i} seats have been reserved for volunteers. "
                f"An independent panel of {n+3} members will review the arrangements and publish its "
                f"findings at a public meeting in {places[(i+1)%18]} next month.")
        rows.append(dict(title=title, body=body, topic=INTERESTS[topic],
                         url=f"https://reports.fixture.org/{date}/{i}",
                         published_at=f"{date}T{6+i%12:02d}:15:00Z"))
    return rows


def scenario(root, sequence):
    if sequence not in DEVELOPMENT + VERIFICATION:
        raise ValueError("unknown fictional sequence")
    dates = [f"201{sequence//10}-03-{d:02d}" for d in range(1, 11)]
    cfg = Config(dates[0], tuple(dates[1:6]), tuple(dates[6:9]), dates[9], "extractive", 1703, 24000)
    for i, date in enumerate(dates[:-1]):
        write(root / f"{date}.json", reports(sequence, date, i))
    return cfg
