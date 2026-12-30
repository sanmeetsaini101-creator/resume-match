"""Check that quotes the model cites as evidence really appear in the resume.

This is the main guard against hallucination: a requirement only counts as met if at least one
quote can be found in the extracted resume text. Matching is done on a normalized form so that
harmless differences (case, punctuation, smart quotes, line breaks, bullets) don't cause misses,
while a quote with different *words* never matches.
"""
from __future__ import annotations

import re
import unicodedata

_NON_ALNUM = re.compile(r"[^0-9a-z+#]+")  # keep + and # so "C++" / "C#" stay distinct from "C"
_ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…)\s*")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return _NON_ALNUM.sub(" ", text).strip()


class ResumeIndex:
    """Pre-normalized resume text for repeated quote lookups."""

    def __init__(self, resume_text: str):
        self._norm = f" {normalize(resume_text)} "

    def contains(self, quote: str) -> bool:
        """True if every ellipsis-separated part of the quote appears, in order, on word boundaries."""
        parts = [normalize(p) for p in _ELLIPSIS.split(quote or "")]
        parts = [p for p in parts if p]
        if not parts:
            return False
        pos = 0
        for part in parts:
            found = self._norm.find(f" {part} ", pos)
            if found < 0:
                return False
            pos = found + len(part) + 1
        return True

    def verified(self, quotes: list[str]) -> list[str]:
        return [q for q in quotes if self.contains(q)]
