"""Exports preserve evidence and HTTPS transport retains certificate verification."""

import io
import json
import ssl

import pytest

from app import _transcript_text


@pytest.mark.parametrize("language,labels", [("zh", ["你", "AI 面试官", "文字改进建议", "转写未完成"]),
                                            ("en", ["Candidate", "AI Interviewer", "Written coaching", "partial transcript"])])
def test_download_preserves_speakers_timestamps_and_partial_status(language, labels):
    record = {"language": language, "incomplete": True, "turns": [
        {"speaker": "candidate", "text": "SQL 分析 📊", "timestamp": "2026-11-23T05:12:00Z", "final": False},
        {"speaker": "interviewer", "text": "Explain the result."},
        {"speaker": "feedback", "text": "Add evidence."},
    ]}
    text = _transcript_text(record)
    assert all(label in text for label in labels)
    assert "13:12 UTC+08:00" in text
    assert "SQL 分析 📊" in text.encode("utf-8").decode("utf-8")
    assert "Add evidence." in text


def test_firecrawl_transport_validates_tls_and_sends_only_search_metadata(monkeypatch):
    from coach import firecrawl_service
    captured = {}
    class Response(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *args): self.close()
    def urlopen(request, *, timeout, context):
        captured.update(request=request, timeout=timeout, context=context)
        return Response(json.dumps({"success": True, "data": {"web": []}}).encode())
    monkeypatch.setattr(firecrawl_service.urllib.request, "urlopen", urlopen)
    result = firecrawl_service._post_search("fixture", {"query": "Example analyst interview", "limit": 1}, 5)
    assert result["success"] is True
    assert captured["context"].verify_mode == ssl.CERT_REQUIRED
    assert captured["context"].check_hostname
    assert json.loads(captured["request"].data) == {"query": "Example analyst interview", "limit": 1}
