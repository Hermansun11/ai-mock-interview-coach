"""Product service defaults."""

from coach.product_models import OpenAIProductSettings


def test_default_models_by_task():
    settings = OpenAIProductSettings()

    assert settings.text_model == "gpt-6-luna"
    assert settings.review_model == "gpt-6.2-sol"
    assert settings.realtime_model == "gpt-realtime-2.1-mini"


def test_luna_prepares_resume_images_and_organizes_firecrawl_results(monkeypatch):
    import json
    from types import SimpleNamespace
    from coach import openai_service
    from coach.product_models import ResearchSource

    calls = []
    source = ResearchSource(title="SQL interview", url="https://www.nowcoder.com/discuss/123",
                            domain="nowcoder.com", snippet="Explain how to deduplicate orders.")
    def create(**payload):
        calls.append(payload)
        if isinstance(payload["input"], list):
            return SimpleNamespace(output_text="Data Analyst, SQL")
        return SimpleNamespace(output_text=json.dumps({"summary": "SQL practice", "likely_topics": [], "reported_process": [], "preparation_tips": [], "reference_questions": []}))
    monkeypatch.setattr(openai_service, "_client", lambda _: SimpleNamespace(responses=SimpleNamespace(create=create)))

    settings = OpenAIProductSettings()
    assert "SQL" in openai_service.parse_resume_image(settings, data=b"test", filename="image.png")
    brief = openai_service.research_interview_experience(settings, company="Example", role="Analyst",
                                                        job_description="", discovered_sources=[source])
    assert brief.sources == [source]
    assert brief.summary == "SQL practice"
    assert [(p["model"], p["reasoning"]["effort"]) for p in calls] == [
        ("gpt-6-luna", "none"), ("gpt-6-luna", "low")]
    assert str(source.url) in calls[1]["input"] and "tools" not in calls[1]
