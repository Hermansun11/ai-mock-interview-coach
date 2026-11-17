"""Generic competency templates used when no job description is provided."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Competency:
    name: str
    goal: str


DATA_ANALYST: tuple[Competency, ...] = (
    Competency(
        "Framing an analytical question",
        "See whether the candidate can tie a resume project to the decision it supported.",
    ),
    Competency(
        "Metrics and evidence",
        "See whether the candidate can name the metric, the method, and the result.",
    ),
    Competency(
        "Explaining findings",
        "See whether the candidate can make a result understandable to a non-technical partner.",
    ),
)

SOFTWARE_ENGINEER: tuple[Competency, ...] = (
    Competency(
        "Implementation and ownership",
        "See whether the candidate can describe a change they personally shipped.",
    ),
    Competency(
        "Testing and debugging",
        "See whether the candidate can explain how a defect was found and prevented.",
    ),
    Competency(
        "Tradeoffs in delivery",
        "See whether the candidate can explain a design choice and its cost.",
    ),
)

CUSTOM_ROLE: tuple[Competency, ...] = (
    Competency(
        "Relevant past work",
        "See whether the candidate can connect one resume example to the target role.",
    ),
    Competency(
        "Decisions and evidence",
        "See whether the candidate can explain a choice, a method, and an outcome.",
    ),
    Competency(
        "Learning a gap",
        "See whether the candidate can describe how they would approach an unfamiliar task.",
    ),
)


def template_for_role(role: str) -> tuple[Competency, ...]:
    key = " ".join(role.lower().split())
    if key in {"data analyst", "data analysis"}:
        return DATA_ANALYST
    if key in {"software engineer", "software developer", "backend engineer"}:
        return SOFTWARE_ENGINEER
    return CUSTOM_ROLE
