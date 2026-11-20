"""Product service defaults."""

from coach.product_models import OpenAIProductSettings


def test_default_text_model_uses_gpt_5_6_sol():
    settings = OpenAIProductSettings()

    assert settings.text_model == "gpt-5.6-sol"
    assert settings.realtime_model == "gpt-realtime"
