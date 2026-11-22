"""Streamlit component for browser-local preparation, simulation records and reports."""

from typing import Literal

import streamlit as st
from pydantic import BaseModel, Field

from coach.product_models import InterviewReview, ResearchBrief, ResearchSource


class StoredDiscovery(BaseModel):
    policy: int
    query: str
    sources: list[ResearchSource]
    searched_domains: list[str]
    failed_domains: list[str]
    limitations: list[str]


class StoredWorkspace(BaseModel):
    resume_text: str = ""
    company_name: str = ""
    role_name: str = ""
    job_description: str = ""
    language: Literal["zh", "en"] = "zh"
    confirmed: bool = False
    research_skipped: bool = False
    discovery: StoredDiscovery | None = None
    summaries: dict[str, ResearchBrief] = Field(default_factory=dict)


class StoredTurn(BaseModel):
    speaker: Literal["candidate", "interviewer"]
    text: str
    item_id: str = ""
    timestamp: str = ""
    final: bool = True
    phase: Literal["interview", "candidate_questions", "closing"] | None = None


class StoredSimulation(BaseModel):
    id: str
    company: str
    role: str
    mode: Literal["simulation"]
    language: Literal["zh", "en"] = "zh"
    job_description: str = ""
    turns: list[StoredTurn]
    incomplete: bool = False
    ended_at: str = ""
    end_reason: str = "ended"
    snapshot_fingerprint: str
    target_minutes: Literal[10, 20, 30, 40] | None = None
    duration_seconds: int | None = Field(default=None, ge=0)


class StoredReview(BaseModel):
    record_id: str
    transcript_version: str
    snapshot_fingerprint: str
    report: InterviewReview


_JS = r"""
export default function({data, setStateValue}) {
  const workspaceKey = 'mockmate.workspace.v1';
  const recordPrefix = workspaceKey + '.simulation.';
  const reviewPrefix = workspaceKey + '.review.';
  const slot = Symbol.for('mockmate.workspace.bridge');
  if (globalThis[slot]?.id !== data.id) globalThis[slot] = {id:data.id};
  const bridge = globalThis[slot];
  if (data.restore) {
    if (bridge.restored) return;
    bridge.restored = true;
    try {
      const raw = localStorage.getItem(workspaceKey);
      const records = [];
      const reviews = [];
      for (let i = 0; i < localStorage.length; i++) {
        const key = localStorage.key(i);
        const list = key?.startsWith(recordPrefix) ? records : key?.startsWith(reviewPrefix) ? reviews : null;
        if (!list) continue;
        try { list.push(JSON.parse(localStorage.getItem(key))); } catch { /* Skip damaged entries. */ }
      }
      let workspace = null;
      try { workspace = JSON.parse(raw); } catch { /* The history is independent of the draft. */ }
      bridge.workspace = raw;
      setStateValue('restored', {workspace, records, reviews, available:true});
    } catch {
      setStateValue('restored', {available:false});
    }
    return;
  }
  const workspace = JSON.stringify(data.workspace);
  if (data.available && workspace !== bridge.workspace) {
    bridge.workspace = workspace;
    try {
      localStorage.setItem(workspaceKey, workspace);
      if (bridge.error) setStateValue('write_error', false);
      bridge.error = false;
    } catch {
      if (!bridge.error) setStateValue('write_error', true);
      bridge.error = true;
    }
  }
  if (data.record && bridge.savedAttempts?.[data.record.id] !== data.record_attempt) {
    const id = data.record.id;
    const attempt = data.record_attempt;
    (bridge.savedAttempts ??= Object.create(null))[id] = attempt;
    let saved = false;
    try {
      const key = recordPrefix + id;
      const snapshot = JSON.stringify(data.record);
      if (localStorage.getItem(key) === null) localStorage.setItem(key, snapshot);
      saved = localStorage.getItem(key) === snapshot;
    } catch { /* The server retains the record for export in this session. */ }
    setStateValue('receipt', {id, attempt, saved});
  }
  const review = data.review;
  if (review) {
    const {record_id:id, transcript_version:version} = review;
    const key = reviewPrefix + encodeURIComponent(id) + '.' + version;
    const attempt = data.review_attempt;
    if (bridge.reviewAttempts?.[key] === attempt) return;
    (bridge.reviewAttempts ??= Object.create(null))[key] = attempt;
    let saved = false;
    try {
      const record = JSON.parse(localStorage.getItem(recordPrefix + id));
      if (record?.id === id && record.snapshot_fingerprint === review.snapshot_fingerprint) {
        const snapshot = JSON.stringify(review);
        if (localStorage.getItem(key) === null) localStorage.setItem(key, snapshot);
        saved = localStorage.getItem(key) === snapshot;
      }
    } catch { /* Keep the report available for export in this session. */ }
    setStateValue('review_receipt', {id, version, attempt, saved});
  }
}
"""


_COMPONENT = st.components.v2.component(
    "mockmate_browser_workspace", html="<div hidden></div>", js=_JS,
)


def browser_workspace(*, bridge_id: str, ready: bool, available: bool, workspace: dict | None,
                      record: dict | None, record_attempt: int | None = None,
                      review: dict | None = None, review_attempt: int | None = None):
    return _COMPONENT(
        key="browser_workspace",
        data={"id": bridge_id, "restore": not ready, "available": available, "workspace": workspace,
              "record": record, "record_attempt": record_attempt, "review": review, "review_attempt": review_attempt},
        default={"restored": None, "receipt": None, "review_receipt": None, "write_error": False},
        on_restored_change=lambda: None,
        on_receipt_change=lambda: None,
        on_review_receipt_change=lambda: None,
        on_write_error_change=lambda: None,
        height=0,
    )
