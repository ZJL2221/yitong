"""联网搜索：Tavily 优先、360 降级。"""

import yitong.rag.web_search as web_search


def test_search_web_uses_tavily_first(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        web_search,
        "search_tavily",
        lambda query, limit: [
            {"title": "Tavily 结果", "url": "https://a", "snippet": "", "source": "Tavily"}
        ],
    )
    monkeypatch.setattr(
        web_search,
        "search_360",
        lambda *args, **kwargs: calls.append("360") or [],
    )

    hits = web_search.search_web("查询")

    assert hits[0]["source"] == "Tavily"
    assert calls == []


def test_search_web_falls_back_to_360(monkeypatch):
    def boom(query, limit):
        raise RuntimeError("tavily down")

    monkeypatch.setattr(web_search, "search_tavily", boom)
    monkeypatch.setattr(
        web_search,
        "search_360",
        lambda *args, **kwargs: [
            {"title": "360 结果", "url": "https://b", "snippet": "", "source": "360搜索"}
        ],
    )

    hits = web_search.search_web("查询")

    assert hits[0]["source"] == "360搜索"


def test_search_web_falls_back_when_tavily_empty(monkeypatch):
    monkeypatch.setattr(web_search, "search_tavily", lambda query, limit: [])
    monkeypatch.setattr(
        web_search,
        "search_360",
        lambda *args, **kwargs: [
            {"title": "360 结果", "url": "https://b", "snippet": "", "source": "360搜索"}
        ],
    )

    assert web_search.search_web("查询")[0]["source"] == "360搜索"
