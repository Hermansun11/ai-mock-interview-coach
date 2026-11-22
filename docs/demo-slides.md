# AI Mock Interview Coach · 6-minute demo

HKUST MSDM5051 Project 2 · Demo 2026-11-24 · Q&A 2 minutes

Submission `project2.zip` · Due 2026-11-23 23:59 Asia/Shanghai

[Team member names and actual contributions to be added by the group]

Launch with `python -m scripts.run_app`. Rehearse with the supplied sample resumes and check the browser microphone. The spoken interview and feedback require OpenAI access. To demo without external calls, show the local PDF preview and run `node --test tests/voice_manual_turn.test.cjs` from the extracted submission. That test uses simulated audio events.

## 1. Purpose · 0:00–0:35

Select **English**. Show how the app uses a confirmed resume and the target role to run spoken practice. **Simulation** saves feedback for the end. **Training** gives feedback during the practice. Scores serve as coaching feedback.

## 2. Prepare · 0:35–1:20

Upload `samples/data_analyst_resume.pdf`. Point out the editable preview and local PDF extraction. Enter a sample target company and **Data Analyst**, paste `samples/data_analyst_jd.txt` into **Job description (optional)**, choose **Simulation**, then click **Confirm interview details**.

If the PDF preview is unsuitable, use the sample text in `samples/data_analyst_resume.txt`.

## 3. Research and voice · 1:20–2:55

For the timed demo, click **Skip interview research**. The app will use the confirmed resume and role details. If demonstrating research separately, click **Search public interview references**, then **Summarize interview references**. The first action uses Firecrawl. The second sends the public search results and role context to OpenAI.

Choose **Finish answer manually**. Read the disclosure above **Initialize secure voice connection**, click it, then click **Start interview**. After the interviewer finishes the opening, answer briefly and click **Finish answer**. Show the live transcript and a follow-up if one arrives.

Sample answer for rehearsal only

> I built a weekly SQL dashboard for the support team. We used it to track the backlog and identify where tickets stayed open longest.

Click **End interview** and wait for **Transcript saved**.

## 4. Records and feedback · 2:55–3:50

Open **Records** and show the interviewer question and the candidate's transcribed answer. Click **Download transcript**. If time and API access allow, explain the disclosure and click **Generate feedback**. Point out the evidence excerpt, one suggestion, and **Download feedback** when the result is ready.

## 5. Second input and recovery · 3:50–5:10

Return to **Interview** and click **Start new interview**. Upload `samples/software_engineer_resume.pdf`, enter **Software Engineer**, and leave the optional JD blank. Compare the preview and show **Keep as plain text and remove attachment**. The editable text remains while the attachment is removed.

Show the application flow for recovery. Before connecting, an expired credential or failed handshake offers **Renew voice credential**. After connection, ending or an interruption can save the received transcript for review. Rehearse the failure paths with the offline tests.

## 6. Architecture · 5:10–6:00

Streamlit prepares the profile and signs a short-lived voice credential server-side. The browser exchanges audio with OpenAI over WebSocket. Separate search and summary caches keep summary retries focused on existing sources. The record lives in the current session and can be downloaded.

## Q&A · 6:00–8:00

- **What about scanned PDFs?** Use editable text or convert the page to an image. Clicking **Extract resume image using OpenAI** sends the image for recognition.
- **What happens if search fails?** Use partial results where available, or skip research and continue with the confirmed resume and role.
- **How is feedback checked?** Rated dimensions must cite the corresponding answer. The program calculates the aggregate score from assessable dimensions. Check important technical claims independently.
- **Where does information go?** Each external-action button lists the material it sends. The application keeps records in the current session and offers local downloads.
