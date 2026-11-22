# AI Mock Interview Coach

MockMate is a Streamlit app for spoken interview practice in Chinese or English.

1. **Prepare.** Upload a PDF, DOCX, PNG or JPG. Review the editable resume, enter a company and role, and optionally add a job description. PDF and Word extraction run locally. Image extraction sends the image to OpenAI.
2. **Research.** Optionally search public references with Firecrawl, then ask OpenAI to summarize them. Summary retries reuse the search results. You can also skip research.
3. **Interview.** Choose Simulation or Training, then initialize voice and start. Simulation saves feedback for the end. Training gives feedback during practice. Choose automatic turn detection or finish each answer manually. Click End interview to save the received transcript.
4. **Review.** Open Records to download the transcript or request feedback. Scores cite candidate answers and exclude unassessed dimensions. See [scoring](docs/scoring.md).

## Setup

Use Python 3.12 and run these commands from the project directory.

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m scripts.run_app
```

Set `OPENAI_API_KEY`. Add `FIRECRAWL_API_KEY` for optional research. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in `[mockmate]`, or set shell variables. Keep secrets out of Git.

The launcher uses the first non-empty value from shell, `[mockmate]`, legacy top-level Secrets, then defaults. Direct `streamlit run app.py` preserves shell priority with nested Secrets. The app does not load `.env` itself. The OpenAI endpoint is fixed.

`OPENAI_REALTIME_VOICE` accepts `alloy`, `ash`, `ballad`, `cedar`, `coral`, `echo`, `marin`, `sage`, `shimmer`, and `verse`. If blank, the app chooses a preset per interview and retains it for credential renewal. The templates list model settings.

## Data and access

External-action buttons describe the data sent. Use anonymized materials. The browser connects to OpenAI over WebSocket using a temporary credential. Voice requires a microphone and a secure browser context. The app keeps text records in the current session and offers downloads. Public search snippets may be outdated. Rate limits and spend controls are needed before sharing deployment credentials across anonymous users.

## Test and package

```bash
python -m pytest
node --test tests/voice_manual_turn.test.cjs
python scripts/build_project2_zip.py
```

Run the Node command again from the extracted `project2.zip` directory. It uses a simulated voice service and requires no key. The package includes two representative resumes, failure samples, and the [demo script](docs/demo-slides.md).

Add team member names and actual contributions before submitting.
