"""Extract text from a text-based PDF, or accept pasted resume text."""

from dataclasses import dataclass
from io import BytesIO
import re

from pypdf import PdfReader
from pypdf.errors import PdfReadError


@dataclass
class ParseResult:
    text: str
    warnings: list[str]
    error: str | None = None


_REVIEW_WARNING = (
    "Extracted text can be out of order in multi-column or heavily formatted PDFs. "
    "Review and edit it before you generate questions."
)


_SECTION_HEADING = re.compile(
    r"^(summary|profile|objective|experience|work experience|professional experience|"
    r"skills|technical skills|education|projects?|certifications?|awards|publications|languages)$",
    re.I,
)


def _normalize_pdf_text(text: str) -> str:
    """Repair wrapped PDF lines while retaining headings and completed entries."""
    lines: list[str] = []
    previous_raw = ""
    for raw in text.splitlines():
        current = raw.strip()
        if not current:
            previous_raw = ""
            continue
        continuation = (
            lines and previous_raw and not _SECTION_HEADING.fullmatch(lines[-1])
            and not _SECTION_HEADING.fullmatch(current)
            and not re.match(r"^[•*-]\s", current)
            and not re.search(r"[.!?:]$", lines[-1])
            and current[0].islower()
        )
        if continuation:
            if re.search(r"[A-Za-z]-$", lines[-1]) and current[0].isalpha():
                lines[-1] = lines[-1][:-1] + current
            elif previous_raw[-1:].isalpha() and current[0].isalpha():
                # Whitespace at the wrap marks a word boundary in extracted text.
                lines[-1] += current
            else:
                lines[-1] += " " + current
        else:
            lines.append(current)
        previous_raw = raw
    return "\n".join(lines)


def parse_pdf(data: bytes) -> ParseResult:
    """Return extracted text, warnings, or a specific error. Never raises for bad files."""
    if not data:
        return ParseResult(
            text="",
            warnings=[],
            error="This file could not be read as a PDF. It may be damaged. Paste the resume text to continue.",
        )
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            opened = reader.decrypt("")
            if opened == 0:
                return ParseResult(
                    text="",
                    warnings=[],
                    error=(
                        "This PDF is encrypted and could not be opened. "
                        "Paste the resume text to continue."
                    ),
                )
        pages: list[str] = []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
    except PdfReadError:
        return ParseResult(
            text="",
            warnings=[],
            error="This file could not be read as a PDF. It may be damaged. Paste the resume text to continue.",
        )
    except Exception:
        return ParseResult(
            text="",
            warnings=[],
            error="This file could not be read as a PDF. It may be damaged. Paste the resume text to continue.",
        )

    text = _normalize_pdf_text("\n".join(pages))
    if not text:
        return ParseResult(
            text="",
            warnings=[],
            error=(
                "This PDF opened, but it has no extractable text. "
                "Scanned pages need OCR, which this tool does not do. Paste the resume text to continue."
            ),
        )
    warnings = [_REVIEW_WARNING]
    letters = sum(character.isalpha() for character in text)
    if len(text) > 40 and letters / len(text) < 0.4:
        warnings.append(
            "Very little of this file looks like ordinary words. Check that it is a text-based PDF, not a scan."
        )
    return ParseResult(text=text, warnings=warnings, error=None)


def parse_pasted_text(text: str) -> ParseResult:
    """Accept pasted resume text. Empty input is an error, not a blank resume."""
    cleaned = (text or "").strip()
    if not cleaned:
        return ParseResult(
            text="",
            warnings=[],
            error="Pasted resume text is empty. Paste the resume, or upload a text-based PDF.",
        )
    warnings: list[str] = []
    if len(cleaned) < 80:
        warnings.append(
            "This resume text is very short. Questions may be hard to ground in evidence."
        )
    return ParseResult(text=cleaned, warnings=warnings, error=None)
