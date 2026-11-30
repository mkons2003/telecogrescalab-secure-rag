"""Classify a Drive document into the RBAC tag that will govern every chunk.

Fail-closed rules:

1. The first folder under the corpus root is the section (one tag per section).
2. Totgresca minutes get the tag `totgresca` even when they sit under Junta.
   Identification does not depend on a single folder layout: a path segment,
   a filename, or a short title can all mark them. Body text cannot — a junta
   acta that merely *mentions* the festival must stay tagged `junta`.
3. Anything that cannot be placed is `restricted`, readable by junta only
   (via `sees_all`), never by a section member.

The loader never assigns `public` / `internal` here. Those names remain in
`document_tags` for older tests and explicit `INGEST_TAG_RULES`.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

TOTGRESCA_TAG = "totgresca"
JUNTA_ROLE = "junta"
RESTRICTIVE_DEFAULT = "restricted"

# Folder that holds the per-section trees. Matched case-insensitively as a
# path segment so both `TFG/TELECOGRESCA-RAG/Junta/...` and a walk that
# already starts at that folder classify the same way.
DEFAULT_CORPUS_ROOT = "TFG/TELECOGRESCA-RAG"

_TAG_MAX = 64
# Drive folder names that fold to something longer than the web/group slug.
_SECTION_ALIASES = {
    "installacio": "instalacio",  # INSTAL·LACIÓ keeps both L after the middot drops
    "seguretatilogistica": "seguretat",
}
_NOISE_WORDS = (
    "acta",
    "actes",
    "minutes",
    "minuta",
    "reunio",
    "reunió",
    "reunion",
    "assemblea",
    "asamblea",
)


@dataclass(frozen=True, slots=True)
class Classification:
    """How one document was placed in the RBAC vocabulary."""

    tag: str
    section: str | None
    reason: str
    is_totgresca: bool = False


def classify(
    folder_path: str,
    *,
    filename: str = "",
    headings: tuple[str, ...] = (),
    corpus_root: str = DEFAULT_CORPUS_ROOT,
    default_tag: str = RESTRICTIVE_DEFAULT,
) -> Classification:
    """Return the tag for a document given its Drive path and title clues."""
    relative = _relative_segments(folder_path, corpus_root)
    section = _slug(relative[0]) if relative else None

    if _is_totgresca_document(relative, filename, headings):
        return Classification(
            tag=TOTGRESCA_TAG,
            section=section,
            reason="identified as totgresca minutes",
            is_totgresca=True,
        )

    if section:
        return Classification(
            tag=section,
            section=section,
            reason=f"section folder {section!r}",
        )

    return Classification(
        tag=default_tag or RESTRICTIVE_DEFAULT,
        section=None,
        reason="no section folder under the corpus root; fail closed",
    )


def headings_from_blocks(blocks: tuple[dict, ...] | list[dict]) -> tuple[str, ...]:
    """First few extraction headings. Body text is ignored on purpose."""
    found: list[str] = []
    for block in blocks[:8]:
        heading = (block or {}).get("heading")
        if isinstance(heading, str) and heading.strip():
            found.append(heading.strip())
    return tuple(found)


def _relative_segments(folder_path: str, corpus_root: str) -> list[str]:
    """Segments after the corpus root; the whole path if the root is absent."""
    parts = [p for p in folder_path.replace("\\", "/").split("/") if p.strip()]
    root = [p for p in corpus_root.replace("\\", "/").split("/") if p.strip()]
    if root and _prefix_match(parts, root):
        return parts[len(root) :]
    # Walk already started at the corpus folder: skip a lone root-name prefix.
    if parts and root and parts[0].casefold() == root[-1].casefold():
        return parts[1:]
    return parts


def _prefix_match(parts: list[str], root: list[str]) -> bool:
    if len(parts) < len(root):
        return False
    return [p.casefold() for p in parts[: len(root)]] == [p.casefold() for p in root]


def _is_totgresca_document(
    relative: list[str], filename: str, headings: tuple[str, ...]
) -> bool:
    for segment in relative:
        if _is_totgresca_label(segment):
            return True
    if filename and _is_totgresca_label(_filename_label(filename)):
        return True
    for heading in headings[:3]:
        if _is_totgresca_label(heading) and len(heading) <= 80:
            return True
    return False


def _is_totgresca_label(raw: str) -> bool:
    """True when the *label* names totgresca, not when a sentence mentions it.

    Letters and digits are kept; separators are dropped. Known minute-title
    noise (`acta`, years) is stripped. What remains must be a totgresca token.
    `Acta Junta març` mentioning the festival in the body never reaches here.
    `Acta junta totgresca` keeps `juntatotgresca` after stripping `acta` and
    is rejected — that is a junta document, not the festival minutes.
    """
    folded = _fold(raw)
    if "totgres" not in folded:
        return False
    stripped = folded
    for word in _NOISE_WORDS:
        stripped = stripped.replace(_fold(word), "")
    stripped = re.sub(r"\d+", "", stripped)
    return stripped in {"totgresca", "totgresques", "totgresc"}


def _filename_label(filename: str) -> str:
    """Basename without treating dates like 2026/02/18 as folders."""
    name = filename.replace("\\", "/").replace("/", "-")
    if "." in name:
        name = name.rsplit(".", 1)[0]
    return name


def _fold(raw: str) -> str:
    """Lowercase letters and digits only. Matches Google-group matching."""
    text = unicodedata.normalize("NFKD", raw.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return "".join(char for char in text if char.isalnum())


def _slug(raw: str) -> str:
    """Section tag = folded Drive folder name (e.g. IDENTITAT I GÈNERE → identitatigenere)."""
    slug = _fold(raw) or RESTRICTIVE_DEFAULT
    slug = _SECTION_ALIASES.get(slug, slug)
    return slug[:_TAG_MAX]
