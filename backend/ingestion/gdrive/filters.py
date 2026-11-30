"""Decide which Drive folders enter an ingestion run.

Section trees usually look like:

    ENGRESCA'T / Engresca_t / Engresca_t_25 / …
    JUNTA      / 2024       / Actes         / …

The year is in the *folder name* (`25`, `2024-25`, `2023-2024`), never in
Drive's created/modified timestamps — the corpus was bulk-migrated in 2024.

Under a section there is often one intermediate folder that holds every year
folder. The walker descends that wrapper, then keeps only year folders whose
start year is at least `min_year`.
"""

from __future__ import annotations

import re
from enum import Enum

# Full calendar / academic start: `2024`, `2024-25`, `2023-2024`.
_YEAR4 = re.compile(r"(?<!\d)(20\d{2})(?!\d)")
# Two-digit suffix common in Gresca trees: `Engresca_t_25`, `Bar_24`, `23`.
_YEAR2 = re.compile(r"(?:^|[\s_\-./])(\d{2})(?:$|[\s_\-./])")

# Drive folder names for the blue sections of the first load.
BLUE_SECTION_FOLDERS: tuple[str, ...] = (
    "BAR",
    "CATERING",
    "CTU",
    "ENGRESCA'T",
    "ESCENARI",
    "FESTA DE DIA",
    "FINANÇAMENT",
    "IDENTITAT I GÈNERE",
    "INSTAL·LACIÓ",
    "IT",
    "JUNTA",
    "MARQUETING",
    "MULTIMEDIA",
    "MUSICA",
    "PROPAGANDA",
    "SEGURETAT I LOGISTICA",
)


class ChildAction(str, Enum):
    """What to do with one child folder while seeking year folders."""

    ENTER_UNFILTERED = "enter_unfiltered"  # inside an accepted year tree
    ENTER_SEEKING = "enter_seeking"  # wrapper; keep looking for year folders
    ENTER_YEAR = "enter_year"  # accepted year folder; walk freely below
    SKIP = "skip"


def folder_year(name: str) -> int | None:
    """Return the start year encoded in a folder name, if any.

    Prefers a four-digit `20xx` token. Otherwise accepts a two-digit year
    (`_25` → 2025, bare `23` → 2023). Values above 50 as two-digit years are
    ignored so random numbers in names do not look like 2051+.
    """
    match = _YEAR4.search(name)
    if match:
        return int(match.group(1))

    match = _YEAR2.search(name.strip())
    if not match:
        return None
    yy = int(match.group(1))
    if yy > 50:
        return None
    return 2000 + yy


def is_recent_year_folder(
    name: str, *, min_year: int, max_year: int | None = None
) -> bool:
    """True when `name` is a year folder within `[min_year, max_year]`."""
    year = folder_year(name)
    if year is None or year < min_year:
        return False
    if max_year is not None and year > max_year:
        return False
    return True


def classify_children(
    names: list[str], *, min_year: int, max_year: int | None = None
) -> dict[str, ChildAction]:
    """Decide how to treat each child folder name at a 'seeking years' level.

    If any sibling looks like a year folder, this level *is* the year shelf:
    keep years in `[min_year, max_year]`, skip the rest (and plantilles).

    If none look like years, treat every child as a possible wrapper
    (ENGRESCA'T → Engresca_t) and keep seeking underneath.
    """
    yearish = {name for name in names if folder_year(name) is not None}
    if yearish:
        actions: dict[str, ChildAction] = {}
        for name in names:
            if name in yearish and is_recent_year_folder(
                name, min_year=min_year, max_year=max_year
            ):
                actions[name] = ChildAction.ENTER_YEAR
            else:
                actions[name] = ChildAction.SKIP
        return actions
    return {name: ChildAction.ENTER_SEEKING for name in names}
