# AI Mock Interview Coach

Text practice interview for one target role. You confirm a resume, choose Data Analyst, Software Engineer, or a custom role, and may paste a job description. The coach asks three main questions, one at a time. Each main question allows at most one follow-up. A sufficient answer moves on, and a follow-up is not forced. You can review the full transcript and download a Markdown report.

Questions are tied to a resume quote. If a job description asks for a skill the resume does not show, one question may be marked hypothetical. It does not claim you did that work. With no job description, the coach uses a labeled generic competency template for the role.

The report scores four practice dimensions from 1 to 5: relevance, specificity and evidence, logic and clarity, and reasoning and reflection. Each score cites an answer and a suggestion. A dimension with too little evidence is marked cannot be fully assessed and is left out of the overall score, which the program computes. STAR notes appear only for past-experience questions. One revised answer is included for the question that most needs work. Missing facts stay as placeholders such as [add the actual metric].

Scores are practice feedback. They are not a hiring recommendation and do not estimate an offer probability. Fluent wording is not treated as technical correctness. The program, not the model, controls the stage, question order, follow-up limit, and retries.

## Modes and keys

Offline demo mode runs the full flow with no API key. Its questions, follow-ups, and scores are local rules. The screen and the report say they are offline demo output, not live model generation.

Live mode calls one OpenAI-compatible chat endpoint. Set `LLM_API_KEY` or `OPENAI_API_KEY`. Optional settings are `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, and `LLM_MAX_RETRIES`. Use environment variables or `.streamlit/secrets.toml`. Copy `.env.example` or `.streamlit/secrets.toml.example`. Do not commit real keys.

In live mode, the resume, job description, and answers are sent to that provider when you submit a form. The app keeps them in the current session and does not write them to disk. Use the anonymized files in `samples/` for class. A rerun does not call the model again. If a step fails, use Retry this step. Saved answers stay in place.

## Samples

`samples/` includes a Data Analyst resume and job description, a Software Engineer resume and job description, text PDFs of both resumes, an empty paste, an empty PDF, and an unreadable file.

## Limits

No voice, video, OCR, accounts, database, saved history, JSON export, language toggle, or report charts. Refreshing the browser clears the session. [Team member names and actual contributions to be added by the group]. `PLAN.md` is the scope. `docs/demo-slides.md` is the 6-minute demo script with 2-minute Q&A backup.

| Module | Owns |
| --- | --- |
| `app.py` | Streamlit forms, display, and download |
| `coach/resume_parser.py` | PDF text, paste text, and errors |
| `coach/interview.py` | Stage, order, follow-up quota, retries |
| `coach/llm_client.py` | API, timeout, limited retries, validation |
| `coach/feedback.py` | Score rollup and Markdown export |
| `coach/offline_demo.py` | Labeled offline questions and scores |

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

```bash
pytest
```

Build the submission archive (overwrites `project2.zip`; excludes local state and secret files):

```bash
.venv/bin/python scripts/build_project2_zip.py
```
