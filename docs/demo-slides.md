# AI Mock Interview Coach — demo slides

First draft for a 6-minute in-class demo plus 2 minutes of questions.
Course: HKUST MSDM5051 Project 2. Submission deadline: 2026-11-23 23:59 Asia/Shanghai.
Do not assign slides to named teammates in this draft. `PLAN.md` left the roster open.

---

## 1. What the tool is

A text mock interview grounded in the candidate's resume.

- Upload a text PDF or paste the resume, then edit the extracted text.
- Choose Data Analyst, Software Engineer, or a custom role. A job description is optional.
- Answer three main questions. At most one follow-up each.
- Download a Markdown practice report.

Say out loud whether this run is **offline demo** or **live API**. Offline output is local rules, not a live model.

---

## 2. Why the flow is narrow

The useful parts are: questions from the resume, one follow-up when the answer is thin, and feedback that cites the answer.

Out of this demo: voice, video, OCR, accounts, a database, web search, multi-agent frameworks, history after refresh, JSON export, charts, and a language toggle.

---

## 3. Who controls the interview

| Program | Model, live mode only |
| --- | --- |
| Stage, question order, follow-up quota, end, retry | Read the resume, write questions, spot one gap, write feedback |
| Overall score from valid 1–5 dimensions | Dimension scores, with an answer id and a suggestion |
| Strip STAR unless the question is past experience | One revised answer, with placeholders for unknown facts |

Streamlit only displays and submits. Business modules do not import it. One OpenAI-compatible client. Pydantic checks the shape. Extra checks require a real resume quote.

---

## 4. Demo, minutes 0:00–3:30

1. Point at the offline-demo banner, or say the key is configured for live mode.
2. Upload `samples/data_analyst_resume.pdf`. Show the extracted text and edit the box if a line looks out of order.
3. Paste `samples/data_analyst_jd.txt`. It asks for Apache Spark, which the resume does not list.
4. Generate the plan. On question 1, read the resume quote under "Why this is being asked."
5. Answer in one short sentence, such as "I built it." Show that a follow-up appears, and that the first answer is already in the record.
6. Answer question 2 with a baseline and a result. Point out that no second follow-up is forced when the answer is specific.

---

## 5. Demo, minutes 3:30–5:20

1. Reach the Spark question. Read the **Hypothetical** label. Say that the tool is not claiming this work is on the resume.
2. Finish the answer. If you want the "no experience" path, say "I do not have experience with Spark" and show that the coach does not keep pressing.
3. Open the report.
   - One score names an answer id.
   - STAR appears on a past-experience question.
   - STAR is omitted on the hypothetical question.
   - The single revised answer contains a placeholder such as `[add the actual metric]`.
4. Download the Markdown file.
5. Say that the overall score is computed by the program. Dimensions marked "cannot be fully assessed" are excluded.

---

## 6. Failure and close, minutes 5:20–6:00

1. Reset. Upload `samples/failure_empty.pdf` or `samples/failure_unreadable.pdf`.
2. Read the error. The paste box is still there. No interview has started, so there is nothing to lose.
3. If a live step fails instead, show Retry this step: the saved answer remains, and the question index does not skip.
4. Close: this is practice feedback, not a hiring recommendation and not an offer probability.

Backup if the network or key fails: stay on offline demo and say so before the first question.

---

## 7. What the audience can ask

- Why not ask a follow-up every time? Because a sufficient answer should move on. The quota is one.
- What if the PDF is a scan? There is no OCR. Paste the text.
- Are the scores a hiring signal? No. Fluency is not technical correctness.
- Where do resumes go? Live mode sends the current session to the configured provider. The app does not save them to disk. Offline mode does not call a provider.
