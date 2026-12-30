"""Turn an uploaded resume PDF into clean text, or fail with a message the person can act on."""
from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from resume_match.errors import InputError

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 6
MAX_CHARS = 25_000
MIN_ALNUM_CHARS = 200  # less than this almost always means a scanned (image-only) PDF


@dataclass(frozen=True)
class ExtractedText:
    text: str
    pages: int
    truncated: bool


def clean_text(raw: str) -> str:
    """Normalize PDF-extracted text without changing its words.

    - NFKC turns ligatures (U+FB01 'fi') and full-width characters into plain letters.
    - Words hyphenated across a line break are re-joined ("manage-\\nment" -> "management").
    - Soft hyphens and zero-width characters are removed; runs of spaces are collapsed.
    """
    text = unicodedata.normalize("NFKC", raw)
    text = text.replace("­", "").replace("​", "").replace("﻿", "")
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text(data: bytes, *, max_pages: int = MAX_PAGES, max_chars: int = MAX_CHARS) -> ExtractedText:
    if not data:
        raise InputError("The uploaded file is empty.", code="EMPTY_FILE")
    if len(data) > MAX_BYTES:
        raise InputError("The resume must be 5 MB or smaller.", code="FILE_TOO_LARGE")
    if not data.lstrip()[:5] == b"%PDF-":
        raise InputError("The file isn't a PDF. Please export your resume as a PDF and try again.", code="NOT_PDF")

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Many PDFs are "encrypted" with an empty user password only to block editing.
            if not reader.decrypt(""):
                raise InputError("This PDF is password-protected. Please upload an unprotected copy.",
                                 code="PDF_ENCRYPTED")
        pages = len(reader.pages)
        if pages == 0:
            raise InputError("The PDF has no pages.", code="EMPTY_FILE")
        if pages > max_pages:
            raise InputError(f"The resume has {pages} pages; the limit is {max_pages}.", code="TOO_MANY_PAGES")
        raw = "\n".join((page.extract_text() or "") for page in reader.pages)
    except InputError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise InputError("The PDF couldn't be read. Try exporting it again from your editor.",
                         code="PDF_UNREADABLE", detail=f"{type(exc).__name__}: {exc}") from exc

    text = clean_text(raw)
    if sum(ch.isalnum() for ch in text) < MIN_ALNUM_CHARS:
        raise InputError(
            "No readable text was found in this PDF. It may be a scanned image; "
            "please upload a PDF exported from a word processor.", code="NO_TEXT")

    truncated = len(text) > max_chars
    return ExtractedText(text=text[:max_chars], pages=pages, truncated=truncated)
