# AI Mock Interview Coach

MockMate is a bilingual AI interview practice app that helps candidates prepare with their resume and target role, practice in a live voice interview, and review feedback grounded in their answers.

**Primary developer:** [@Hermansun11](https://github.com/Hermansun11), with contributions from project collaborators.

**Built with:** Python, Streamlit, OpenAI Realtime, and optional Firecrawl search.

## How it works

1. **Prepare.** Upload a PDF, DOCX, PNG or JPG. Review the editable resume, enter a company and role, and optionally add a job description. PDF and Word extraction run locally. Image extraction sends the image to OpenAI.
2. **Research.** Optionally search public references with Firecrawl, then ask OpenAI to summarize them. Summary retries reuse the search results. You can also skip research.
3. **Interview.** Choose Simulation or Training, then initialize voice and start. For a simulation, choose 10, 20, 30 or 40 minutes, including time for your questions. The countdown starts when the interviewer opens the live session. The app saves after closing and draining the final transcript. You can also end early. Training gives written feedback during practice.
4. **Review.** Open Records to download the transcript or select **Generate review**. Long transcripts are processed in sections. Reports give the actual dialogue and answer coverage with evidence from the candidate's words. See [scoring](docs/scoring.md).

The unified interface covers preparation, the voice interview, simulation records, AI reports, and local service settings. See the [design system](docs/ui-design-system.md) and [UI implementation notes](docs/ui-implementation.md).

## Getting started

Run from source using the development setup below. Voice interviews and AI features require your own OpenAI API key; Firecrawl is optional for research. Some features send resume content, interview audio, or transcripts to external services. Review the data and access section before use.

Service settings can store provider keys in the operating system credential store for the current user.

## Development setup

Use Python 3.12. Clone the repository and create a virtual environment:

```bash
git clone https://github.com/Hermansun11/ai-mock-interview-coach.git
cd ai-mock-interview-coach
python -m venv .venv
```

Activate it for your platform:

```bash
# macOS / Linux
source .venv/bin/activate
```

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

Then install dependencies and launch the app:

```bash
pip install -r requirements.txt
python -m scripts.run_app
```

Set `OPENAI_API_KEY`. Add `FIRECRAWL_API_KEY` for optional research. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in `[mockmate]`, or set shell variables. Keep secrets out of Git.

The launcher uses the first non-empty value from shell, `[mockmate]`, legacy top-level Secrets, then defaults. Direct `streamlit run app.py` preserves shell priority with nested Secrets. The app does not load `.env` itself. The OpenAI endpoint is fixed.

`OPENAI_REALTIME_VOICE` accepts `alloy`, `ash`, `ballad`, `cedar`, `coral`, `echo`, `marin`, `sage`, `shimmer`, and `verse`. If blank, the app chooses a preset per interview and retains it for credential renewal. The templates list model settings.

## Data and access

External-action buttons describe the data sent. Use anonymized materials. Voice requires a microphone and a secure browser context. The browser connects to OpenAI over WebSocket using a temporary credential. During simulation Q&A, the latest candidate transcript helps the same Realtime service decide whether to answer or close. Training uses the same service for written coaching and creates no saved record. Open Records to download a simulation transcript or request a review.

The app keeps resume text, target job details, current research, simulation transcripts and generated reviews in this browser's site data. Reviews are linked to the interview record and transcript version, and can be reopened from the same browser profile and site address without another model request. Original attachments, audio and API keys stay out of browser storage. Clear the site's data to remove its saved material, particularly on a shared browser. If browser storage is unavailable, download any records or reviews you want to keep before reloading. Public search snippets may be outdated. Rate limits and spend controls are needed before sharing deployment credentials across anonymous users.

If a reply has not started after 15 seconds, use **Retry this reply** in the same interview. The app keeps the candidate transcript and confirms the previous response is no longer active before creating the replacement. In the browser console, filter for `[MockMate Realtime]` to see the response creation, first audio packet, playback scheduling and completion timings. The log includes local turn and attempt numbers; it excludes transcripts, audio and credentials.

## Build the macOS app

Install `requirements-desktop.txt` and run `python -m scripts.build_desktop` on macOS. Run `python -m tests.desktop_package_smoke MockMate.app --launcher` and `python -m tests.macos_window_smoke` for native offline checks. `tests/desktop_settings_browser.py` checks the service settings UI using fake providers.

## Test and package locally

```bash
python -m pytest
node --test tests/voice_manual_turn.test.cjs
python scripts/build_project2_zip.py
```

The Node tests use a simulated voice service and require no key. The optional packaging script creates `project2.zip` locally; it is not a published release. The repository includes sample resumes and a [demo script](docs/demo-slides.md).

## License

Released under the [MIT License](LICENSE).
