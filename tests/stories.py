"""Synthetic event reports for offline tests only."""
from crossword.contracts import INTERESTS


def story(name, i, date):
    region = ("valley", "island", "coast", "town", "park", "county")[i % 6]
    title = f"{name} wins the {region} exhibition number {i}"
    # Vary the named participants and measurements across reports so the
    # fixtures exercise deduplication without simulating syndicated copies.
    paragraphs = [
        f"{name} wins the {region} exhibition number {i} after a tightly contested vote. "
        f"The {region} jury gave {name} a final score of {i + 72} points. "
        f"The organisers welcomed {200+i} visitors to the {region} hall this year.",
        f"At the opening of the exhibition {name} showed {4+i} new designs alongside "
        f"{8+i} historic pieces. In the {region} hall, {18+i} students spent the morning "
        f"talking to {name} about the design process and trying out the tools.",
        f"The award means {name} can now take a team of {6+i} artists to the national show. "
        f"Before then {name} plans to invite {i+31} young visitors from the {region} schools "
        f"to a practical workshop on the final day of the exhibition.",
    ]
    return dict(title=title, body="\n".join(paragraphs), topic=INTERESTS[i % 3],
                url=f"https://news.fixture.org/{date}/{i}", published_at=date+"T10:00:00Z")
