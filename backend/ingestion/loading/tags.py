"""Decide which RBAC tag a document is loaded under.

`documents.tag_id` is the only thing standing between a document and a role that
should not read it: every retrieval is pre-filtered by the tags a role has been
granted. So this resolution fails *closed*. When nothing matches, the document
gets the most restrictive tag rather than a convenient one, which makes the
failure mode "nobody can see it yet" instead of "everybody can".

Three inputs, in order of precedence:

1. An explicit tag for the whole run (`--tag`), for when the operator knows the
   classification of the batch they are loading.
2. Folder rules (`INGEST_TAG_RULES`), matching a Drive folder name to a tag.
3. Section classification from the corpus root (first folder = section tag;
   totgresca minutes get `totgresca` even under Junta).
4. The default tag (`INGEST_DEFAULT_TAG`), which must stay restrictive.

Explicit `--tag` / `INGEST_TAG_RULES` names must already exist in
`document_tags`. Section tags discovered from Drive folders are created by
`rbac_seed.ensure_section_rbac` before the load writes anything.
"""

from __future__ import annotations

from dataclasses import dataclass

from ingestion.loading.classify import RESTRICTIVE_DEFAULT, classify


class TagRuleError(ValueError):
    """The configured tag rules could not be parsed."""


@dataclass(frozen=True, slots=True)
class TagPolicy:
    """How this run assigns tags."""

    default_tag: str = RESTRICTIVE_DEFAULT
    rules: tuple[tuple[str, str], ...] = ()
    override: str | None = None
    # None disables section classification. "" means the path already starts at
    # the section (Shared Drive name). A non-empty value is stripped as prefix.
    corpus_root: str | None = None

    @property
    def candidate_tags(self) -> frozenset[str]:
        """Every tag this policy could ever produce.

        Checked against `document_tags` before a run starts, so a typo in
        `--tag` or in a rule aborts immediately instead of being discovered one
        document at a time — or, for a document that already has a tag, never
        being noticed at all.
        """
        names = {self.default_tag, *(tag for _, tag in self.rules)}
        if self.override:
            names.add(self.override)
        return frozenset(names)

    def resolve(
        self,
        folder_path: str,
        *,
        filename: str = "",
        headings: tuple[str, ...] = (),
    ) -> str:
        """Return the tag for a document in `folder_path`."""
        if self.override:
            return self.override

        segments = {
            segment.strip().casefold()
            for segment in folder_path.split("/")
            if segment.strip()
        }
        for folder, tag in self.rules:
            if folder in segments:
                return tag

        if self.corpus_root is None:
            return self.default_tag

        return classify(
            folder_path,
            filename=filename,
            headings=headings,
            corpus_root=self.corpus_root,
            default_tag=self.default_tag,
        ).tag


def parse_tag_rules(raw: str) -> tuple[tuple[str, str], ...]:
    """Parse `folder=tag,folder=tag` into ordered, case-folded pairs.

    Order is preserved so the first matching rule wins, which lets a narrow
    folder rule sit in front of a broader one.
    """
    rules: list[tuple[str, str]] = []
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        folder, separator, tag = entry.partition("=")
        if not separator or not folder.strip() or not tag.strip():
            raise TagRuleError(
                f"Tag rule {entry!r} is not in 'folder=tag' form. Example: "
                "INGEST_TAG_RULES=actes=internal,cartells=public"
            )
        rules.append((folder.strip().casefold(), tag.strip()))
    return tuple(rules)


def build_policy(
    *,
    default_tag: str,
    rules: str = "",
    override: str | None = None,
    corpus_root: str | None = None,
) -> TagPolicy:
    root: str | None
    if corpus_root is None:
        root = None
    else:
        root = corpus_root.strip()
    return TagPolicy(
        default_tag=(default_tag or RESTRICTIVE_DEFAULT).strip(),
        rules=parse_tag_rules(rules),
        override=(override or None),
        corpus_root=root,
    )
