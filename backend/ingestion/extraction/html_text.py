"""HTML extraction.

Script and style elements are removed before text extraction; leaving them in
injects CSS and JavaScript into the embeddings, which produces chunks that
match on syntax rather than meaning.
"""

from __future__ import annotations

from bs4 import BeautifulSoup

from ingestion.extraction.models import ExtractedDocument, TextBlock


def extract(content: bytes) -> ExtractedDocument:
    soup = BeautifulSoup(content, "lxml")
    for element in soup(["script", "style", "noscript"]):
        element.decompose()

    blocks: list[TextBlock] = []
    current_heading: str | None = None

    for element in soup.find_all(
        ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "pre"]
    ):
        text = element.get_text(" ", strip=True)
        if not text:
            continue
        if element.name.startswith("h"):
            current_heading = text
        blocks.append(
            TextBlock(
                order=len(blocks),
                text=text,
                locator={"tag": element.name},
                heading=current_heading,
            )
        )

    if not blocks:
        fallback = soup.get_text(" ", strip=True)
        if fallback:
            blocks.append(TextBlock(order=0, text=fallback, locator={"tag": "body"}))

    return ExtractedDocument(blocks=tuple(blocks), backend="beautifulsoup4")
