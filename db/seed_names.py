"""Shared name pools for seed data.

Used by both the app's startup seeder (``app/main.py``) and the standalone
migration runner (``db/migrate.py``). Stdlib-only on purpose so the migration
runner keeps working without importing the ``app`` package.
"""

from __future__ import annotations

import random

# First-name pools are split by gender so a generated name can match a
# patient's salutation; last names are mixed in at random.
MALE_FIRST_NAMES = [
    "Lukas", "Maximilian", "Felix", "Jonas", "David", "Tobias", "Florian",
    "Sebastian", "Matthias", "Andreas", "Stefan", "Markus", "Christian",
    "Daniel", "Michael", "Thomas", "Alexander", "Philipp", "Simon", "Martin",
]
FEMALE_FIRST_NAMES = [
    "Anna", "Lena", "Sophie", "Marie", "Laura", "Julia", "Sarah", "Lisa",
    "Hannah", "Katharina", "Magdalena", "Elena", "Johanna", "Theresa", "Nina",
    "Eva", "Clara", "Emma", "Mia", "Sophia",
]
LAST_NAMES = [
    "Gruber", "Huber", "Bauer", "Wagner", "Müller", "Pichler", "Steiner",
    "Moser", "Mayer", "Hofer", "Leitner", "Berger", "Fuchs", "Eder", "Fischer",
    "Schmid", "Winkler", "Weber", "Schwarz", "Maier", "Lang", "Baumgartner",
    "Wimmer", "Wolf", "Brunner",
]


def random_name(is_male: bool) -> str:
    """Return a random ``First Last`` name matching the given gender."""
    pool = MALE_FIRST_NAMES if is_male else FEMALE_FIRST_NAMES
    return f"{random.choice(pool)} {random.choice(LAST_NAMES)}"
