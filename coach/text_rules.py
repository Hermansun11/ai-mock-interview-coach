"""Small text checks shared by the controller and the offline demo."""

import re

_LACKS_EXPERIENCE = re.compile(
    r"("
    r"\bno (such )?experience\b"
    r"|\bi (do not|don't|dont) have (any |much )?(experience|exposure|background)\b"
    r"|\bi have no (experience|exposure|background)\b"
    r"|\bi (haven't|have not) done (this|that|it)\b"
    r"|\bnot familiar with\b"
    r"|没有相关经历|没有相关经验|没有经验|没做过"
    r")",
    re.IGNORECASE,
)


def normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def lacks_experience(text: str) -> bool:
    """True when the user says they do not have the experience being asked about."""
    return bool(_LACKS_EXPERIENCE.search(text or ""))


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text or ""))
