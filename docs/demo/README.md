# Product walkthrough

The [static demo](https://hermansun11.github.io/ai-mock-interview-coach/demo/) lets a reader inspect the product and a sample assessment without an account, microphone or API key. It performs no model calls, accepts no uploads, collects no answers and uses no third-party scripts or analytics. Its screenshots and video come from the real Streamlit application running synthetic provider responses. Every score and suggestion in the sample is authored fixture data, not a measured live-model result.

The recording is approximately 68 seconds. A separate [records-screen capture](../media/records.png) shows where the saved synthetic transcript can be downloaded and reviewed.

## View locally

From the repository root:

```bash
python -m http.server 8000 --bind 127.0.0.1 --directory docs
```

Open `http://127.0.0.1:8000/demo/`. The static demo requires only Python's standard library to serve; dependencies below are needed to regenerate its assets.

## Reproduce the screenshots and recording

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m scripts.capture_showcase --hold-seconds 12
python -m scripts.build_showcase
```

The capture command runs the existing product acceptance path against a temporary server bound to `127.0.0.1`. It strips OpenAI/Firecrawl environment variables, loads an empty Secrets file, replaces provider calls with fixtures and blocks browser requests outside the local server. It supplies synthetic microphone and audio events rather than recording a person. Raw recordings go into the ignored `docs/media/recording/` directory.

For the published MP4, encode the newly recorded WebM using FFmpeg:

```bash
ffmpeg -i path/to/new-recording.webm -an -c:v libx264 -crf 25 -preset medium -pix_fmt yuv420p -movflags +faststart docs/media/walkthrough.mp4
```

Inspect the resulting screenshots and video before publishing them. The generated sample data and Markdown download use the production review models, quote validation and export function.

GitHub Pages serves `main` → `/docs`, with `docs/.nojekyll` keeping this a static site. The interview application itself is not deployed by this demo.
