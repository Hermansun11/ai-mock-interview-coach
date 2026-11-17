# AI Mock Interview Coach — 6-minute demo

HKUST MSDM5051 Project 2 · Demo: 2026-11-24 · Q&A: 2 minutes.
Submission: `project2.zip`, due 2026-11-23 23:59 Asia/Shanghai.

Do not assign slides to named teammates. Keep the roster and contributions open:
[Team member names and actual contributions to be added by the group]

Preparation: run `streamlit run app.py`, select **Offline demo**, and open the sample
text files for copying. Rehearse with these anonymized inputs. Offline questions,
follow-ups, and scores are local rules, not live model generation. All answers below
are rehearsal examples, not additional claims about a real candidate. Keep this
Markdown deck available alongside the browser. The timed sections total 6:00.

---

## 1. Purpose and boundaries · 0:00–0:35 (35 seconds)

**Show:** title and offline banner.

**Say:** “This is text interview practice for one target role. We confirm a resume,
answer three main questions with at most one follow-up each, and download feedback.
Today we use offline demo mode: no API key or network is needed. Scores are practice
feedback, not hiring recommendations or offer probabilities.”

---

## 2. Representative input 1: Data Analyst · 0:35–1:20 (45 seconds)

**Do:** upload `samples/data_analyst_resume.pdf`. Show the editable extraction
preview. Paste `samples/data_analyst_jd.txt` into **Job description (optional)**.
Keep **Data Analyst** and click **Generate interview plan**.

**Say:** “The resume includes SQL dashboards and an activation experiment. The JD
asks for Apache Spark, which this resume does not show.” Open **Why this is being
asked** on Q1 and point to the quoted resume evidence.

Paste fallback for this input: `samples/data_analyst_resume.txt` → **Use pasted text**.

---

## 3. Follow-up and Spark gap · 1:20–2:55 (95 seconds)

**Do:** submit Q1 answer `I built it.` Show the follow-up and saved A1. Submit this
rehearsal answer to the follow-up:

> I owned the weekly ticket pull because the team needed a stable number, so I
> filtered 90 days and the open backlog moved from 100 tickets to 82 tickets.

**Say:** “The initial answer lacks detail. Only one follow-up is allowed, and the
original answer stays in the transcript.”

For Q2, submit:

> I defined the activation metric with product partners because we needed a shared
> outcome. I chose a 14-day window over daily clicks, and activation moved from
> 22 percent to 27 percent in the welcome email test.

**Show:** Q3 appears directly, without a forced follow-up on Q2.

**Say:** “This sufficient answer moves on under the offline rules; it does not
prove technical correctness.” Read Q3's **Hypothetical** label and Spark prompt.
“This asks how I would approach unfamiliar work, without claiming I used Spark.”
Submit `I do not have experience with Spark.` Show that the interview finishes
without pressing again.

---

## 4. Evidence and report · 2:55–3:40 (45 seconds)

**Do:** point out question progress and the numeric dimension scores; show one dimension's answer reference and suggestion, the transcript,
Q1's STAR notes, and Q3's absence of STAR. Point to the single revised answer and
its `[add the actual metric]` placeholder. Click **Download Markdown report**.

**Say:** “The program computes the overall score from assessable dimensions;
‘cannot be fully assessed’ dimensions are excluded. Unknown facts remain
placeholders. Both this screen and the report label the output as offline.”

---

## 5. Representative input 2: Software Engineer · 3:40–4:40 (60 seconds)

**Do:** click **Reset interview**. Upload `samples/software_engineer_resume.pdf`
(or paste `samples/software_engineer_resume.txt` and click **Use pasted text**).
Select **Software Engineer**. Clear the previous JD; leave it blank. Generate.

**Show:** the **Generic competency template** notice and Q1's evidence about the
FastAPI refund service and idempotency. This is a new plan for a different resume
and role. Submit:

> I designed the refund service with idempotency keys because clients retry requests.
> I chose a stored request key over trusting the client, and I would verify that
> 2 identical requests produce only 1 refund.

**Show:** progression to Q2. “Without a JD, the template is explicitly labeled;
the questions still quote this resume.” A second full interview is unnecessary
within the time limit. Optional rehearsal variant: use
`samples/software_engineer_jd.txt` to show the Kubernetes hypothetical gap.

---

## 6. Failure recovery and architecture · 4:40–6:00 (80 seconds)

**Do:** reset; upload `samples/failure_empty.pdf`. Read the **no extractable text**
error. Alternate failure: `samples/failure_unreadable.pdf` gives **could not be
read as a PDF**. Show the paste box is still usable. Paste
`samples/software_engineer_resume.txt`, click **Use pasted text**, verify the
preview, keep **Software Engineer**, clear the JD, and generate a valid plan.

**Say:** “No OCR is included. A failed upload does not block pasted text.”

Display this architecture table for the last 25 seconds:

| Program | Generation |
| --- | --- |
| Stage, question order, one-follow-up quota, retries | Offline: local rules |
| Validation and overall score | Optional live: one OpenAI-compatible endpoint |
| Transcript and Markdown export | Questions, follow-up suggestions, dimension feedback |

**Close:** “Streamlit handles the interface; separate Python modules handle parsing,
workflow, generation, and feedback. Live mode is optional if a key is configured;
we are not calling it in this demo. Live inputs go to that provider. Current-session
text is not saved to disk by the app. Refresh can clear the session.”

---

## Q&A backup · 6:00–8:00 (up to 2 minutes)

Use about 30 seconds per answer; open the relevant screen only if asked.

- **Why not follow up every time?** A sufficient answer moves on. The controller
  enforces one follow-up per main question, including hypothetical follow-ups.
- **What if a PDF is scanned or broken?** There is no OCR. Show the failure error
  and paste fallback. `samples/failure_empty_paste.txt` also tests empty text.
- **Can we trust the scores?** They are practice feedback with answer references.
  Fluency is not technical correctness; schema checks do not guarantee truth.
  STAR applies only to past-experience questions.
- **What if live mode fails, and where do inputs go?** Live mode sends inputs to
  the configured provider. Saved answers and the question index survive a failed
  generation step; **Retry this step** retries that step. Do not induce a live
  failure in class. Stay offline if the key or network is unavailable. The app
  holds text in the current session; it provides no accounts or persistent history.

Contribution question: use the group's actual completed roster; until supplied,
retain [Team member names and actual contributions to be added by the group].
