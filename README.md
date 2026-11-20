# AI Mock Interview Coach

A Streamlit product for spoken interview preparation. Users upload a PDF, DOCX, PNG, or JPG resume; enter the target company, role, and job description; and choose Simulation or Training mode.

Choose 中文 or English before initializing the voice session; the selected language controls the interface, interviewer, transcription, and new feedback. The language is locked during an active interview. Existing records retain their original language.

## Product flow

1. **Prepare** — local PDF/DOCX text extraction, or OpenAI vision for image resumes. Users review the extracted text.
2. **Research** — a server-side Firecrawl key discovers public search metadata from Nowcoder, CSDN, Juejin, and CNBlogs; OpenAI cautiously organizes it. The app does not log in, bypass access controls, or automatically scrape result pages. Sources remain clickable links.
3. **Interview** — browser microphone audio connects directly to OpenAI Realtime through WebRTC using a short-lived client secret. The long-lived key remains server-side. The flow covers self-introduction, resume details, behavioral questions inspired by the P&G Eight Questions, professional questions, candidate questions, and closing.
4. **Review** — the Records page keeps the session transcript. Audio is not stored by default.

Simulation mode preserves interview immersion and delays feedback until the end. Training mode asks the voice interviewer to provide one strength, one important gap, and an actionable improvement after every answer, then allows a retry.

Before initializing the voice connection, choose automatic turn detection or **手动完成回答**. In the latter mode, the microphone opens automatically after the interviewer finishes; click **完成回答** when your answer is complete. The **结束** button ends the whole interview and saves the transcript.

The optional review scores up to ten candidate responses across four evidence-cited practice dimensions. It excludes unassessed dimensions and calculates the overall score in code; see `docs/scoring.md` for anchors and limits. The result is coaching feedback, not a hiring assessment.

## Setup

Python 3.12 is recommended.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

The deployer configures `OPENAI_API_KEY` and `FIRECRAWL_API_KEY` server-side through environment variables or Streamlit Secrets; end users never see or configure keys. Recommended defaults are `gpt-realtime` for realtime voice and `gpt-5.4-mini` for research organization, resume vision, and interview review. Each uncached preparation performs at most four domain-limited searches (up to five results each). Copy `.env.example` or `.streamlit/secrets.toml.example`; never commit real keys.

## Privacy and limitations

Live features send resumes, JDs, research context, and interview content to OpenAI. Use anonymized material and review the provider's data controls. Public interview reports can be incomplete, outdated, or inaccessible behind login walls. The app searches public results only. Browser microphone permission, HTTPS deployment, WebRTC network access, OpenAI model access, and API quota are required. Session records are not a persistent database and disappear when the Streamlit session ends.

## Test and package

```bash
pytest
python scripts/build_project2_zip.py
```

The repository includes two representative resumes/JDs and failure samples. Business logic is under `coach/`; the trusted Streamlit WebRTC component is `voice_component.py`.

Firecrawl's current Free plan includes 1,000 credits/month. A basic search costs 2 credits for up to 10 results; pricing can change, so check [Firecrawl pricing](https://www.firecrawl.dev/pricing.md). Shared platform credentials require server-side rate limits and spend monitoring before an anonymous production launch.

## Official service references

- [Realtime with WebRTC](https://platform.openai.com/docs/guides/realtime-webrtc)
- [Web search](https://developers.openai.com/api/docs/guides/tools-web-search)
- [Images and vision](https://developers.openai.com/api/docs/guides/images-vision)
- [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)
- [Firecrawl Search](https://docs.firecrawl.dev/features/search)
- [Firecrawl pricing](https://www.firecrawl.dev/pricing.md)

Team members and actual contributions must be completed before course submission.
