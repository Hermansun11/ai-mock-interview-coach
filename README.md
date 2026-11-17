# AI Mock Interview Coach

Text practice interview for one target role. Confirm a resume, choose Data Analyst, Software Engineer, or a custom role, and optionally paste a JD. The coach asks three main questions, one at a time. Each main question allows at most one follow-up. Sufficient answers move on. A progress bar shows the current question and follow-up state. Review the transcript and download a Markdown report.

Questions are tied to a resume quote. If a job description asks for a skill the resume does not show, one question may be marked hypothetical. It does not claim you did that work. With no job description, the coach uses a labeled generic competency template for the role.

The report scores four practice dimensions from 1 to 5: relevance, specificity and evidence, logic and clarity, and reasoning and reflection. Each score cites an answer and a suggestion. An on-screen chart averages assessed scores by dimension; Markdown stays text-only. A dimension with too little evidence is marked cannot be fully assessed and is left out of the overall score, which the program computes. STAR notes appear only for past-experience questions. One revised answer is included for the question that most needs work. Missing facts stay as placeholders such as [add the actual metric].

Scores are practice feedback. They are not a hiring recommendation and do not estimate an offer probability. Fluent wording is not treated as technical correctness. The program controls stages, order, follow-up limits, and retries.

## Modes and keys

Offline demo mode runs the full flow with no API key. Its questions, follow-ups, and scores are local rules. The screen and the report say they are offline demo output, not live model generation.

Live mode calls one OpenAI-compatible chat endpoint. Set `LLM_API_KEY` or `OPENAI_API_KEY`. Optional settings are `LLM_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, and `LLM_MAX_RETRIES`. Use environment variables or `.streamlit/secrets.toml`. Copy `.env.example` or `.streamlit/secrets.toml.example`. A DeepSeek example is in those files: `LLM_BASE_URL=https://api.deepseek.com` and `LLM_MODEL=deepseek-flash`. Do not commit real keys.

Live submissions send resumes, JDs, and answers to the provider. The app holds them in-session, without disk storage. Use the anonymized files in `samples/` for class. Reruns make no model calls. Retry failures without losing answers.

## Deploy

For [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app), select the GitHub repository and branch, with `app.py` as entry point. Dependencies install from `requirements.txt`. Offline mode needs no secrets. For live mode, copy settings from `.streamlit/secrets.toml.example` into Advanced settings → Secrets; `.env.example` lists equivalent local environment settings. Never commit real keys.

## Samples

`samples/` includes a Data Analyst resume and job description, a Software Engineer resume and job description, text PDFs of both resumes, an empty paste, an empty PDF, and an unreadable file.

## Limits

No voice, video, OCR, accounts, database, saved history, JSON export, language toggle. Refreshing the browser clears the session. [Team member names and actual contributions to be added by the group]. See `PLAN.md` for scope and `docs/demo-slides.md` for the 6-minute demo and Q&A.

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

Build `project2.zip` (excludes local state and secrets):

```bash
.venv/bin/python scripts/build_project2_zip.py
```
