# Offline review-contract evaluation

This small, hand-labeled set contains **26 synthetic scenarios**. It runs production transcript selection, Pydantic review validation, quote verification, score aggregation and batch planning. It makes no provider calls and needs no key.

```bash
python -m scripts.evaluate_review
python -m scripts.evaluate_review --check
```

The first command writes [results.json](results.json). The second also checks that the checked-in results match the dataset and implementation. Results include SHA-256 fingerprints so the input and relevant source versions can be identified. CI runs the second command.

| Scenario group | Cases | Property checked |
| --- | ---: | --- |
| Transcript selection | 8 | Chinese/English answers, courtesies, readiness, explicit Q&A, unfinished turns, mixed clarification and stable IDs |
| Evidence validation | 10 | Exact quotes accepted; cross-answer, invented, paraphrased, empty and too-short scored quotes rejected; null scores allowed; score range enforced |
| Coverage | 2 | Missing and duplicate answer assessments rejected |
| Aggregation | 3 | Null dimensions excluded, dimensions equally weighted, no score invented when all are unassessable |
| Batching | 3 | Many answers, a long Unicode answer and late dialogue preserved with question context |

## What the result means

A passing case means the deterministic application behavior matched the supplied label. These are authored regression scenarios, not a representative sample of real users or unseen model outputs. A quote can be genuine yet irrelevant to an assessment. This evaluation does not measure whether feedback is helpful, whether a technical answer is correct, speech recognition quality, response latency or cost. In particular, it checks that an abstention is representable; it does not prove that a model abstains appropriately.

## Next live evaluation

A separate opt-in study should use anonymized answers with human annotations for relevance of cited evidence, usefulness of the suggestion and appropriateness of abstention. Record the rubric, model/version, prompt, date, input/output and reviewer disagreement, and keep a held-out set. Report failures as well as aggregate results. No such live-model result is claimed in this repository.
