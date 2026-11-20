"""Product service defaults."""

from coach.product_models import OpenAIProductSettings


def test_default_text_model_uses_gpt_5_4_mini():
    settings = OpenAIProductSettings()

    assert settings.text_model == "gpt-5.4-mini"
    assert settings.realtime_model == "gpt-realtime"
