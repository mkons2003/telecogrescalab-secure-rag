"""Map Google Workspace groups to the section role a question may use.

A person in several sections searches all of them at once. Someone in none
searches only the shared totgresca tag. A board group sees every section.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

_SKIP = frozenset({"totgresca", "restricted"})
_SPLIT = re.compile(r"[.\-_\s]+")
# Same aliases as Drive classify, so a long group name still finds the short role.
_SECTION_ALIASES = {
    "installacio": "instalacio",
    "seguretatilogistica": "seguretat",
}


def sections_from_groups(
    groups: Sequence[str],
    roles: Sequence[tuple[str, bool]],
) -> str:
    """Return the stage role key for these group names.

    `roles` is `(role_name, sees_all)`. The key is `junta` when a board group
    matches, `totgresca` when nothing matches, or `catering+musica` when
    several sections match. totgresca is always included by the role grants,
    so it is not repeated in the key.
    """
    sections: dict[str, str] = {}
    boards: dict[str, str] = {}
    for name, sees_all in roles:
        clean = name.strip().casefold()
        if not clean or clean in _SKIP:
            continue
        key = _fold(clean)
        bucket = boards if sees_all else sections
        bucket[key] = clean
        for alias, target in _SECTION_ALIASES.items():
            if _fold(target) == key:
                bucket[alias] = clean

    found_board: list[str] = []
    found: list[str] = []
    for raw in groups:
        board = _match(raw, boards)
        if board:
            found_board.append(board)
            continue
        section = _match(raw, sections)
        if section:
            found.append(section)
    if found_board:
        ordered = sorted(set(found_board))
        return "junta" if "junta" in ordered else ordered[0]
    names = sorted(set(found))
    if not names:
        return "totgresca"
    return "+".join(names)


def group_labels(groups: Sequence[str]) -> list[str]:
    """Short names of the groups Google sent, without the domain."""
    labels = []
    for raw in groups:
        local = raw.split("@", 1)[0].strip().casefold()
        if local and local not in labels:
            labels.append(local)
    return labels


def _match(raw: str, folded_to_name: dict[str, str]) -> str | None:
    local = raw.split("@", 1)[0].strip().casefold()
    if not local:
        return None
    pieces = [_fold(local)]
    pieces.extend(_fold(part) for part in _SPLIT.split(local) if part)
    for key in pieces:
        if key in folded_to_name:
            return folded_to_name[key]
    return None


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return "".join(char for char in text if char.isalnum())
