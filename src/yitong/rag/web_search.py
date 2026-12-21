"""联网搜索：优先走 Tavily MCP，失败再降级到 360 搜索结果页。"""

import html as html_lib
import logging
import re

import httpx

from yitong.rag.tavily import search_tavily

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.so.com/s"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

_TITLE = re.compile(
    r'<h3[^>]*class="res-title[^"]*"[^>]*>\s*<a[^>]*?data-mdurl="([^"]+)"[^>]*>(.*?)</a>',
    re.S,
)
_SNIPPET = re.compile(r'<p class="res-desc">(.*?)</p>', re.S)


def _clean(fragment: str) -> str:
    """去掉高亮标签和多余空白。"""
    text = re.sub(r"<[^>]+>", "", fragment)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def parse_results(page: str, max_results: int = 5) -> list[dict]:
    """从搜索页 HTML 里提取结果，方便脱离网络做测试。"""
    matches = list(_TITLE.finditer(page))
    results: list[dict] = []
    seen: set[str] = set()

    for index, match in enumerate(matches):
        url = html_lib.unescape(match.group(1)).strip()
        title = _clean(match.group(2))
        if not url.startswith("http") or not title or url in seen:
            continue

        # 摘要一定出现在当前结果标题之后、下一条结果之前
        end = matches[index + 1].start() if index + 1 < len(matches) else len(page)
        snippet_match = _SNIPPET.search(page, match.end(), end)
        snippet = _clean(snippet_match.group(1)) if snippet_match else ""

        seen.add(url)
        results.append(
            {
                "title": title,
                "url": url,
                "snippet": snippet,
                "source": "360搜索",
            }
        )
        if len(results) >= max_results:
            break

    return results


def search_360(query: str, max_results: int = 5, timeout: float = 15.0) -> list[dict]:
    """360 兜底：按关键词搜索，失败返回空列表。"""
    try:
        response = httpx.get(
            SEARCH_URL,
            params={"q": query},
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("联网搜索失败：%s", exc)
        return []

    return parse_results(response.text, max_results)


def search_web(query: str, max_results: int = 5, timeout: float = 15.0) -> list[dict]:
    """Tavily 优先；异常、超时或空结果都降级到 360。"""
    try:
        hits = search_tavily(query, max_results)
    except Exception as exc:
        logger.warning("Tavily 搜索失败，降级 360：%s", exc)
        hits = []

    if hits:
        return hits
    return search_360(query, max_results, timeout)
