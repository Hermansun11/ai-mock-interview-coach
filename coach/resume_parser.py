"""Extract resume text from PDF/DOCX locally and validate image uploads."""

from dataclasses import dataclass
from io import BytesIO
import re
from zipfile import BadZipFile, ZipFile
import warnings

from docx import Document
from pypdf import PdfReader
from PIL import Image


@dataclass
class ParseResult:
    text: str
    warnings: list[str]
    error: str | None = None
    needs_vision: bool = False


_REVIEW_WARNING = (
    "Extracted text can be out of order in multi-column or heavily formatted files. "
    "Review and edit it before you start the interview."
)
_MAX_UPLOAD_BYTES = 15 * 1024 * 1024
_MAX_PDF_PAGES = 30
_MAX_DOCX_EXPANDED_BYTES = 60 * 1024 * 1024
_MAX_DOCX_ENTRIES = 500
_SUPPORTED_IMAGES = {"png", "jpg", "jpeg"}
_SECTION_HEADING = re.compile(
    r"^(summary|profile|objective|experience|work experience|professional experience|"
    r"skills|technical skills|education|projects?|certifications?|awards|publications|languages)$",
    re.I,
)


def _normalize_pdf_text(text: str) -> str:
    """Repair obvious PDF wraps while preserving a word boundary."""
    lines: list[str] = []
    previous_raw = ""
    for raw in text.splitlines():
        current = raw.strip()
        if not current:
            previous_raw = ""
            continue
        continuation = (
            lines
            and previous_raw
            and not _SECTION_HEADING.fullmatch(lines[-1])
            and not _SECTION_HEADING.fullmatch(current)
            and not re.match(r"^[•*-]\s", current)
            and not re.search(r"[.!?:]$", lines[-1])
            and current[0].islower()
        )
        if continuation:
            if re.search(r"[A-Za-z]-$", lines[-1]) and current[0].isalpha():
                lines[-1] = lines[-1][:-1] + current
            elif previous_raw[-1:].isalpha() and current[0].isalpha():
                # pypdf may hard-wrap in the middle of a word ("ov\ner") or at
                # a normal word boundary ("weekly\nsql"). Join only a short
                # trailing fragment; otherwise preserve a space.
                tail = re.search(r"([A-Za-z]+)$", lines[-1])
                if tail and len(tail.group(1)) <= 4:
                    lines[-1] += current
                else:
                    lines[-1] += " " + current
            else:
                lines[-1] += " " + current
        else:
            lines.append(current)
        previous_raw = raw
    return "\n".join(lines)


def parse_pdf(data: bytes) -> ParseResult:
    if not data:
        return _error("This file could not be read as a PDF. Paste the resume text to continue.")
    if len(data) > _MAX_UPLOAD_BYTES:
        return _error("The PDF exceeds 15MB. Compress it and try again.")
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and reader.decrypt("") == 0:
            return _error("This PDF is encrypted and could not be opened.")
        if len(reader.pages) > _MAX_PDF_PAGES:
            return _error(f"The PDF has more than {_MAX_PDF_PAGES} pages. Upload a shorter resume.")
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception:
        return _error("This file could not be read as a PDF. It may be damaged.")
    text = _normalize_pdf_text("\n".join(pages))
    if not text:
        return ParseResult(
            text="",
            warnings=[],
            error=(
                "This PDF opened, but it has no extractable text. "
                "Convert scanned pages to PNG/JPG for OpenAI vision, or paste the resume text."
            ),
            needs_vision=True,
        )
    warnings = [_REVIEW_WARNING]
    letters = sum(character.isalpha() for character in text)
    if len(text) > 40 and letters / len(text) < 0.4:
        warnings.append("Very little of this file looks like ordinary words. Review the extraction carefully.")
    return ParseResult(text=text, warnings=warnings)


def parse_docx(data: bytes) -> ParseResult:
    if not data:
        return _error("This Word document is empty or unreadable.")
    if len(data) > _MAX_UPLOAD_BYTES:
        return _error("The Word document exceeds 15MB. Compress it and try again.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            expanded = sum(item.file_size for item in entries)
            if len(entries) > _MAX_DOCX_ENTRIES or expanded > _MAX_DOCX_EXPANDED_BYTES:
                return _error("The Word document expands beyond safe processing limits.")
        document = Document(BytesIO(data))
        parts = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
        for table in document.tables:
            for row in table.rows:
                values = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if values:
                    parts.append(" | ".join(values))
    except (BadZipFile, Exception):
        return _error("This Word document could not be read. Upload a valid .docx file.")
    text = "\n".join(parts).strip()
    if not text:
        return ParseResult(
            text="",
            warnings=[],
            error="No editable text was found in this DOCX. Export it as PDF or upload the resume image directly.",
            needs_vision=False,
        )
    return ParseResult(text=text, warnings=[_REVIEW_WARNING])


def parse_resume_upload(data: bytes, filename: str) -> ParseResult:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix == "pdf":
        return parse_pdf(data)
    if suffix == "docx":
        return parse_docx(data)
    if suffix in _SUPPORTED_IMAGES:
        if not data:
            return _error("The image is empty or unreadable.")
        if len(data) > _MAX_UPLOAD_BYTES:
            return _error("The image exceeds 15MB. Compress it and try again.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(data)) as image:
                    if image.format not in {"PNG", "JPEG"}:
                        return _error("The image format does not match a supported PNG or JPG file. Export it as PNG or JPG and try again.")
                    image.verify()
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            return _error("The image resolution is too large. Resize it and try again.")
        except Exception:
            return _error("This image could not be read. Upload another PNG or JPG file, or paste the resume text.")
        return ParseResult(text="", warnings=[], needs_vision=True)
    return _error("Unsupported resume format. Upload PDF, DOCX, PNG, JPG, or JPEG.")


def parse_pasted_text(text: str) -> ParseResult:
    cleaned = (text or "").strip()
    if not cleaned:
        return _error("Pasted resume text is empty.")
    warnings = [] if len(cleaned) >= 80 else ["This resume text is very short."]
    return ParseResult(text=cleaned, warnings=warnings)


def _error(message: str) -> ParseResult:
    return ParseResult(text="", warnings=[], error=message)
