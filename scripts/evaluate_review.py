"""Run the public, offline review-contract evaluation. No API clients are used."""

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from coach.product_models import InterviewReview, REVIEW_DIMENSIONS
from coach.voice_review import plan_review_batches, prepare_transcript, score_summary, validate_review


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "evals/review_cases.json"
RESULTS = ROOT / "evals/results.json"


def review_data(answers, *, quote=None, score=4, scores=None):
    rows = []
    for index, (answer_id, answer) in enumerate(answers.items()):
        values = scores[index] if scores is not None else [score] * 4
        rows.append({
            "answer_id": answer_id, "question_type": "technical", "star": None,
            "strengths": ["Synthetic fixture."], "improvements": ["Synthetic fixture."],
            "dimensions": [
                {"dimension": dimension, "score": value,
                 "evidence_quote": (answer if quote is None else quote) if value is not None else "",
                 "explanation": "Preset assessment; not a model judgment.", "suggestion": "Preset suggestion."}
                for dimension, value in zip(REVIEW_DIMENSIONS, values, strict=True)
            ],
        })
    return {"summary": "Synthetic fixture.", "strengths": ["Synthetic fixture."],
            "improvements": ["Synthetic fixture."], "action_plan": ["Synthetic fixture."],
            "answer_reviews": rows, "improved_answer": None}


def run_case(case):
    kind = case["kind"]
    if kind == "selection":
        transcript, answers, _ = prepare_transcript(case["turns"])
        observed = list(answers)
        return observed == case["expected_ids"], {"answer_ids": observed, "completed_turns": len(transcript)}
    if kind in ("evidence", "coverage"):
        answers = case.get("answers", {"A1": "I checked the source rows.", "A2": "I documented each exception."})
        data = review_data(answers, quote=case.get("quote"), score=case.get("score", 4))
        if case.get("mutation") == "missing":
            data["answer_reviews"].pop()
        elif case.get("mutation") == "duplicate":
            data["answer_reviews"][1] = deepcopy(data["answer_reviews"][0])
        try:
            validate_review(InterviewReview.model_validate(data), answers)
            accepted = True
        except ValueError:
            accepted = False
        return accepted == case["expected_accept"], {"accepted": accepted}
    if kind == "aggregation":
        answers = {f"A{i+1}": f"I checked source batch {i+1}." for i in range(len(case["scores"]))}
        review = InterviewReview.model_validate(review_data(answers, scores=case["scores"]))
        validate_review(review, answers)
        dimensions, overall = score_summary(review)
        values = [dimensions[name] for name in REVIEW_DIMENSIONS]
        return (values == case["expected_dimensions"] and overall == case["expected_overall"]), {
            "dimension_averages": values, "overall": overall,
        }
    if kind == "batching":
        turns = [{"speaker": "interviewer", "text": f"Opening context {i}."}
                 for i in range(case.get("preface_turns", 0))]
        for index in range(case["answer_count"]):
            turns.extend([
                {"speaker": "interviewer", "text": f"Explain validation step {index}."},
                {"speaker": "candidate", "text": "我先核对数据口径与异常行。" * case["padding"]
                 + f"I validated batch {index}. Tail marker {index}."},
            ])
        transcript, answers, _ = prepare_transcript(turns)
        batches = plan_review_batches(transcript, answers)
        reconstructed = {}
        ids = set()
        has_context = True
        for batch in batches:
            context = {item["id"] for item in batch.transcript + batch.question_context}
            ids.update(batch.answer_ids)
            for part in batch.transcript:
                reconstructed[part["id"]] = reconstructed.get(part["id"], "") + part["text"]
                if part["id"] in answers:
                    has_context = has_context and part.get("question_id") in context
        exact = reconstructed == {item["id"]: item["text"] for item in transcript}
        complete = ids == set(answers) and len(answers) == case["answer_count"]
        return exact and complete and has_context, {
            "batches": len(batches), "answers": len(answers), "completed_turns": len(transcript),
            "exact_reconstruction": exact, "complete_answer_ids": complete, "question_context_present": has_context,
        }
    raise ValueError(f"Unknown case kind: {kind}")


def evaluate():
    # Normalize line endings so Windows and Linux identify the same source.
    dataset_bytes = DATASET.read_text(encoding="utf-8").encode("utf-8")
    dataset = json.loads(dataset_bytes)
    rows = []
    for case in dataset["cases"]:
        passed, observed = run_case(case)
        rows.append({"id": case["id"], "kind": case["kind"], "passed": passed, "observed": observed})
    fingerprints = {
        name: hashlib.sha256((ROOT / name).read_text(encoding="utf-8").encode("utf-8")).hexdigest()
        for name in ("coach/product_models.py", "coach/voice_review.py", "scripts/evaluate_review.py")
    }
    return {"scope": dataset["scope"], "dataset_sha256": hashlib.sha256(dataset_bytes).hexdigest(),
            "source_sha256": fingerprints, "cases": len(rows), "passed": sum(row["passed"] for row in rows),
            "categories": dict(sorted(Counter(row["kind"] for row in rows).items())), "results": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if behavior or the checked-in results have changed.")
    args = parser.parse_args()
    report = evaluate()
    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.check:
        if not RESULTS.exists() or RESULTS.read_text(encoding="utf-8") != serialized:
            raise SystemExit("Evaluation results changed. Review the differences and regenerate evals/results.json.")
    else:
        RESULTS.write_text(serialized, encoding="utf-8", newline="\n")
    print(f"Offline review-contract scenarios: {report['passed']} / {report['cases']} passed")
    if report["passed"] != report["cases"]:
        for row in report["results"]:
            if not row["passed"]:
                print(f"FAIL {row['id']}: {row['observed']}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
