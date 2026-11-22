# AI Mock Interview Coach

MockMate is a Streamlit app for spoken interview practice in Chinese or English.

1. **Prepare.** Upload a PDF, DOCX, PNG or JPG. Review the editable resume, enter a company and role, and optionally add a job description. PDF and Word extraction run locally. Image extraction sends the image to OpenAI.
2. **Research.** Optionally search public references with Firecrawl, then ask OpenAI to summarize them. Summary retries reuse the search results. You can also skip research.
3. **Interview.** Choose Simulation or Training, then initialize voice and start. For a simulation, choose 10, 20, 30 or 40 minutes, including time for your questions. The countdown starts when the interviewer opens the live session. The app saves after closing and draining the final transcript. You can also end early. Training gives written feedback during practice.
4. **Review.** Open Records to download the transcript or select **Generate review**. Long transcripts are processed in sections. Reports give the actual dialogue and answer coverage with evidence from the candidate's words. See [scoring](docs/scoring.md).

The unified interface covers preparation, the voice interview, simulation records, AI reports, and local service settings. See the [design system](docs/ui-design-system.md) and [UI implementation notes](docs/ui-implementation.md).

## Run MockMate

### macOS

Open the Apple silicon DMG, drag `MockMate.app` into Applications, and open it. The interview runs in the MockMate window. Quit MockMate to stop its local service. If a previous launcher is already running, quit it before opening the app.

### Windows

1. Use a 64-bit Python 3.12 or 3.13 already installed on your Windows PC. If needed, get the [official Python 3.13 Windows installer](https://www.python.org/downloads/release/python-31317/) and keep the `py` launcher enabled or select **Add python.exe to PATH**.
2. In File Explorer, right-click `project2.zip` and select **Extract All**. Open the extracted folder and double-click `Start-MockMate.cmd` alongside `requirements.txt`. The first run needs internet access to install Python dependencies.
3. MockMate opens in your default browser at `http://127.0.0.1:8501`. Keep the launcher window open while using MockMate. If the browser does not open automatically, enter that address. Close the launcher window to stop the local service.

If the launcher opens the Python download page, it found no compatible runtime through `py` or on PATH. After installing Python, double-click `Start-MockMate.cmd` again.

On either platform, open **Service settings** and save your OpenAI key. Firecrawl is optional. Your operating system stores the keys for the current user and lets MockMate replace or remove them. Saving makes no provider requests. Drafts and transcripts are tied to the browser profile and address that saved them, so records from the experimental Windows WebView2 profile do not automatically appear in the standard browser.

## Development setup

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

External-action buttons describe the data sent. Use anonymized materials. Voice requires a microphone and a secure browser context. The browser connects to OpenAI over WebSocket using a temporary credential. During simulation Q&A, the latest candidate transcript helps the same Realtime service decide whether to answer or close. Training uses the same service for written coaching and creates no saved record. Open Records to download a simulation transcript or request a review.

The app keeps resume text, target job details, current research, simulation transcripts and generated reviews in this browser's site data. Reviews are linked to the interview record and transcript version, and can be reopened from the same browser profile and site address without another model request. Original attachments, audio and API keys stay out of browser storage. Clear the site's data to remove its saved material, particularly on a shared browser. If browser storage is unavailable, download any records or reviews you want to keep before reloading. Public search snippets may be outdated. Rate limits and spend controls are needed before sharing deployment credentials across anonymous users.

If a reply has not started after 15 seconds, use **Retry this reply** in the same interview. The app keeps the candidate transcript and confirms the previous response is no longer active before creating the replacement. In the browser console, filter for `[MockMate Realtime]` to see the response creation, first audio packet, playback scheduling and completion timings. The log includes local turn and attempt numbers; it excludes transcripts, audio and credentials.

## Build the macOS app

Install `requirements-desktop.txt` and run `python -m scripts.build_desktop` on macOS. Run `python -m tests.desktop_package_smoke MockMate.app --launcher` and `python -m tests.macos_window_smoke` for native offline checks. `tests/desktop_settings_browser.py` checks the service settings UI using fake providers.

## Test and package

```bash
python -m pytest
node --test tests/voice_manual_turn.test.cjs
python scripts/build_project2_zip.py
```

Run the Node command again from the extracted `project2.zip` directory. It uses a simulated voice service and requires no key. The package includes two representative resumes, failure samples, and the [demo script](docs/demo-slides.md).

Add team member names and actual contributions before submitting.
