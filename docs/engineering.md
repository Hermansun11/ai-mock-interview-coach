# Engineering checks

## Automated checks

[Offline checks](https://github.com/Hermansun11/ai-mock-interview-coach/actions/workflows/ci.yml) runs on pushes to `main`, pull requests and manual dispatch. It has read-only repository permissions. Python and Node checks run on Ubuntu and Windows; browser acceptance runs on Ubuntu. No provider keys are configured in the workflow.

```bash
python -m pip install -r requirements.txt
python -m pytest -q
node --test tests/voice_manual_turn.test.cjs
python -m scripts.evaluate_review --check
```

| Check | What it establishes |
| --- | --- |
| Python suite | Input/state validation, preparation lifecycle, outbound disclosures, provider payload contracts, review evidence, exports, storage binding and archive contents |
| Node voice suite | Audio turn gating, stale/duplicate events, reply timeouts, retry cancellation, credentials, timed transitions and transcript finalization using simulated events |
| Browser suite | Real Streamlit interactions, desktop/mobile layout, downloads, storage recovery, credential failure, interrupted voice and long reports with synthetic providers |
| Review-contract evaluation | 26 public scenarios with labels and source fingerprints; [scope and results](../evals/README.md) |

For browser checks:

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python tests/voice_recovery_browser.py --screenshots artifacts/browser
```

Browser screenshots are attached to the CI run. A fake audio service exercises the application protocol; it does not test a physical microphone, actual speech recognition, model quality or an external provider's availability. Native macOS desktop checks require macOS and are separate from this CI.

## Known gaps

Two existing PDF line-break cases are marked as strict expected failures in [test_resume_parser.py](../tests/test_resume_parser.py): short words split over lines can be joined incorrectly, and indentation from another paragraph cannot establish a word boundary. The app exposes editable extraction so the candidate can review it before use. On Windows accounts without symlink creation privileges, the archive's symlink-rejection test is skipped; Ubuntu runs that check.

## Case study: recovering one reply without duplicating a turn

**Trigger.** A realtime response can be created without delivering its first audio packet. A candidate needs a way to continue the current interview while preserving the answer already submitted.

**Current behavior.** After the reply wait threshold, the UI offers **Retry this reply**. The client confirms the original response has ended or been cancelled before requesting a replacement. Turn and attempt identifiers let it ignore stale audio and completion events. It does not resubmit the candidate's audio to create the replacement.

**Design trade-off.** Cancellation confirmation avoids overlapping interviewer responses, but it can delay recovery if confirmation does not arrive. The UI retains the transcript and allows the candidate to end the interview; it does not promise seamless network reconnection.

**Evidence.** [Node scenarios](../tests/voice_manual_turn.test.cjs) cover missing audio, unconfirmed cancellation and late events. [Browser acceptance](../tests/voice_recovery_browser.py) checks that retry uses one connection, produces no stale playback and saves the transcript. The phase log records timings without transcripts, audio or credentials. This verifies application behavior with simulated events; it is not a measured live latency improvement. This describes the collaborative current implementation, not an attribution of all recovery work to the primary developer.
