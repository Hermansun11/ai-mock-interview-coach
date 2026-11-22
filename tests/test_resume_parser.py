"""PDF and pasted-text handling."""

from pathlib import Path

import pytest

from coach.resume_parser import parse_pasted_text, parse_pdf
from tests.pdf_factory import blank_pdf, encrypted_pdf, text_pdf

ROOT = Path(__file__).resolve().parents[1]


def test_text_pdf_extracts_words_and_warns_to_review():
    payload = text_pdf(
        "Built a weekly SQL dashboard for support tickets.\nDefined an activation metric with product partners."
    )
    result = parse_pdf(payload)
    assert result.error is None
    assert "SQL dashboard" in result.text
    assert result.warnings
    assert any("multi-column" in warning for warning in result.warnings)


def test_blank_pdf_explains_missing_text():
    result = parse_pdf(blank_pdf())
    assert result.text == ""
    assert result.error is not None
    assert "no extractable text" in result.error.lower()


def test_encrypted_pdf_asks_for_paste():
    result = parse_pdf(encrypted_pdf())
    assert result.error is not None
    assert "encrypted" in result.error.lower()


def test_corrupt_and_empty_files_are_unreadable():
    corrupt = parse_pdf(b"this is not a pdf")
    empty = parse_pdf(b"")
    assert corrupt.error is not None and "could not be read" in corrupt.error.lower()
    assert empty.error is not None and "could not be read" in empty.error.lower()


def test_empty_paste_is_an_error_and_short_paste_warns():
    empty = parse_pasted_text(" \n\t")
    assert empty.error is not None
    assert "empty" in empty.error.lower()
    short = parse_pasted_text("Too short to be a resume.")
    assert short.error is None
    assert short.warnings
    long_text = "Built a weekly SQL dashboard for support tickets and explained the backlog trend."
    assert len(long_text) >= 80
    ok = parse_pasted_text(long_text)
    assert ok.error is None
    assert ok.text == long_text
    assert ok.warnings == []


def test_committed_failure_samples_fail_and_sample_pdfs_extract():
    empty_paste = parse_pasted_text((ROOT / "samples" / "failure_empty_paste.txt").read_text(encoding="utf-8"))
    unreadable = parse_pdf((ROOT / "samples" / "failure_unreadable.pdf").read_bytes())
    empty_pdf = parse_pdf((ROOT / "samples" / "failure_empty.pdf").read_bytes())
    analyst = parse_pdf((ROOT / "samples" / "data_analyst_resume.pdf").read_bytes())
    engineer = parse_pdf((ROOT / "samples" / "software_engineer_resume.pdf").read_bytes())
    assert empty_paste.error is not None
    assert unreadable.error is not None
    assert empty_pdf.error is not None
    assert analyst.error is None and "SQL" in analyst.text
    assert engineer.error is None and "pytest" in engineer.text


def test_sample_pdf_repairs_wrapped_words_and_preserves_sections():
    result = parse_pdf((ROOT / 'samples/data_analyst_resume.pdf').read_bytes())
    for phrase in (
        'cut the open backlog by 18 percent over two quarters',
        'welcome email, lifting 14-day activation from 22 percent to 27 percent',
        'the billing file disagreed',
        'partners who do not write queries',
    ):
        assert phrase in result.text
    for fragment in ('percent ov\n', 'welcome emai\n', '\nl, lifting', '\ner two quarters', '\nile disagreed'):
        assert fragment not in result.text
    assert '\nExperience\n' in result.text
    assert '\nSkills\n' in result.text


def test_pdf_normalization_rejoins_hyphenated_continuations():
    from coach.resume_parser import _normalize_pdf_text

    assert _normalize_pdf_text('Experience\nBuilt a dash-\nboard for partners.\nSkills\nSQL') == (
        'Experience\nBuilt a dashboard for partners.\nSkills\nSQL'
    )


def test_wrapped_pdf_samples_match_their_plain_text_words():
    for name in ("data_analyst_resume", "software_engineer_resume"):
        actual = parse_pdf((ROOT / "samples" / f"{name}.pdf").read_bytes())
        expected = (ROOT / "samples" / f"{name}.txt").read_text()
        assert actual.error is None
        assert actual.text.split() == expected.split()


@pytest.mark.xfail(strict=True, reason="B15 deferred: short words at PDF line breaks can still be joined")
def test_ordinary_wrapped_short_words_keep_their_boundaries():
    result = parse_pdf(text_pdf("We used\ndata from\nsales"))
    assert result.error is None
    assert result.text == "We used data from sales"


@pytest.mark.xfail(strict=True, reason="B15 deferred: another paragraph's indentation cannot prove a split word")
def test_equal_width_with_other_paragraph_indentation_preserves_word_boundaries():
    lines = ["Started with " + "team " * 14 + "we used", "data weekly.",
             "Worked with " + "some " * 14 + "you used", " metrics weekly."]
    assert len(lines[0]) == len(lines[2])
    result = parse_pdf(text_pdf("\n".join(lines)))
    assert result.error is None
    assert "we used data weekly." in result.text
    assert "you used metrics weekly." in result.text
