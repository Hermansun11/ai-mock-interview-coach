"""Server-side Firecrawl discovery for public interview-experience links.

This module uses Search only. It never logs in, supplies cookies, bypasses access
controls, or automatically scrapes result pages. The platform API key must stay
on the server.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from coach.product_models import ResearchSource

FIRECRAWL_SEARCH_URL = "https://api.firecrawl.dev/v2/search"
# Search-result metadata only. We do not automatically scrape result pages.
# These sources gave the best relevance/coverage in a live Chinese interview query.
ALLOWED_DOMAINS = ("nowcoder.com", "blog.csdn.net", "juejin.cn", "cnblogs.com")
MAX_RESULTS_PER_DOMAIN = 5
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class FirecrawlDiscovery:
    sources: list[ResearchSource]
    credits_used: int
    searched_domains: list[str]
    limitations: list[str]


def search_public_interview_experience(
    *,
    api_key: str,
    company: str,
    role: str,
    timeout_seconds: float = 30.0,
) -> FirecrawlDiscovery:
    """Run one bounded Search request per allowed domain and retain public metadata only."""
    if not api_key.strip():
        raise ValueError("平台尚未配置 FIRECRAWL_API_KEY。")
    query = _bounded_query(company, role)
    sources: dict[str, ResearchSource] = {}
    credits = 0
    limitations: list[str] = []
    searched: list[str] = []

    for domain in ALLOWED_DOMAINS:
        payload = {
            "query": query,
            "sources": [{"type": "web"}],
            "limit": MAX_RESULTS_PER_DOMAIN,
            "includeDomains": [domain],
            "country": "CN",
            "location": "China",
            "safe": True,
            "highlights": False,
            "ignoreInvalidURLs": True,
            "timeout": min(int(timeout_seconds * 1000), 30_000),
        }
        try:
            data = _post_search(api_key, payload, timeout_seconds)
        except RuntimeError as exc:
            limitations.append(f"{domain}: {exc}")
            continue
        searched.append(domain)
        credits += max(0, int(data.get("creditsUsed") or 0))
        web = (data.get("data") or {}).get("web") or []
        for item in web[:MAX_RESULTS_PER_DOMAIN]:
            source = _safe_source(item, expected_domain=domain)
            if source is not None:
                sources[str(source.url)] = source
        warning = str(data.get("warning") or "").strip()
        if warning:
            limitations.append(f"{domain}: {warning[:240]}")

    if not sources:
        limitations.append("未发现可验证的公开索引结果；不会由模型猜测或补写面经。")
    return FirecrawlDiscovery(
        sources=list(sources.values()),
        credits_used=credits,
        searched_domains=searched,
        limitations=limitations,
    )


def _post_search(api_key: str, payload: dict[str, Any], timeout_seconds: float) -> dict[str, Any]:
    request = urllib.request.Request(
        FIRECRAWL_SEARCH_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "AI-Mock-Interview-Coach/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        detail = exc.read(1000).decode("utf-8", "replace")
        if exc.code == 402:
            raise RuntimeError("Firecrawl credits 已用尽。") from exc
        if exc.code == 429:
            raise RuntimeError("Firecrawl 请求过于频繁，请稍后再试。") from exc
        raise RuntimeError(f"Firecrawl 返回 HTTP {exc.code}: {detail[:180]}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError("Firecrawl 暂时无法访问或请求超时。") from exc
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("Firecrawl 响应超过安全大小限制。")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Firecrawl 返回了无法解析的响应。") from exc
    if not isinstance(data, dict) or data.get("success") is False:
        raise RuntimeError(str(data.get("error") or "Firecrawl 搜索失败。")[:240])
    return data


def _safe_source(item: dict[str, Any], *, expected_domain: str) -> ResearchSource | None:
    url = str(item.get("url") or "").strip()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if parsed.scheme != "https" or not (host == expected_domain or host.endswith("." + expected_domain)):
        return None
    title = str(item.get("title") or host).strip()[:300]
    snippet = str(item.get("description") or "").strip()[:800]
    try:
        return ResearchSource(title=title, url=url, domain=host, snippet=snippet)
    except ValueError:
        return None


def _bounded_query(company: str, role: str) -> str:
    company = " ".join(company.split())[:120]
    role = " ".join(role.split())[:160]
    if not company or not role:
        raise ValueError("公司名称和岗位名称不能为空。")
    return f'"{company}" "{role}" (面经 OR 面试 OR 一面 OR 二面)'
