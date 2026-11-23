"""Browser persistence accepts retained models from before a source reload."""
import importlib.util
import sys
from pathlib import Path
from dataclasses import replace
import pytest
from pydantic import ValidationError
from workspace_component import StoredDiscovery
from tests.test_research_workflow import prepared
from tests.test_resume_lifecycle import button


def test_retained_search_and_summary_models_survive_rerun(monkeypatch):
    spec = importlib.util.spec_from_file_location('retained_product_models', Path('coach/product_models.py'))
    old = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, old)
    spec.loader.exec_module(old)
    page, search, summary, _ = prepared(monkeypatch)
    button(page, '搜索公开面经').click().run()
    button(page, '整理面经摘要').click().run()
    assert not page.exception
    cache = page.session_state['research_discovery_cache']
    for key, (discovery, expires) in list(cache.items()):
        sources = [old.ResearchSource.model_validate(s.model_dump(mode='json')) for s in discovery.sources]
        # Reproduce the exact prior failure: equal names, different model classes.
        with pytest.raises(ValidationError):
            StoredDiscovery(policy=1,query='fixture',sources=sources,searched_domains=[],failed_domains=[],limitations=[])
        cache[key] = replace(discovery, sources=sources), expires
    summaries = page.session_state['research_summary_cache']
    for key, brief in list(summaries.items()):
        summaries[key] = old.ResearchBrief.model_validate(brief.model_dump(mode='json'))
    before = search.call_count, summary.call_count
    page.run()
    assert not page.exception
    assert (search.call_count,summary.call_count) == before
    assert cache and summaries
    button(page,'跳过面经').click().run()
    page.radio(key='page').set_value('记录').run()
    assert not page.exception
