"""给模型用的检索工具。

用 LangChain 的 @tool 装饰器声明：函数签名和 docstring 就是工具描述，
模型根据问题语义自己决定要不要调用、调用哪一个——这里不做关键词路由。

工具只负责取数据并返回 JSON；编号和来源收集仍在 api/chat.py 里完成，
因为编号必须和前端来源列表严格对应。检索函数由调用方注入，测试可以直接替换。
"""

import json
import logging
from collections.abc import Callable

from langchain_core.tools import tool

logger = logging.getLogger(__name__)

Searcher = Callable[[str], list[dict]]


def _dump(kind: str, hits: list[dict], error: str | None = None) -> str:
    """工具统一返回 JSON，调用方再编号、登记来源。"""
    return json.dumps({"kind": kind, "hits": hits, "error": error}, ensure_ascii=False)


def build_tools(
    web_enabled: bool,
    search_local: Searcher,
    search_web: Searcher,
    local_enabled: bool = True,
) -> list:
    """按本次请求生成工具：只下发真正能用的那些。

    知识库关闭时不再提供 search_campus：这个工具只会返回「检索已关闭」，
    模型拿到这种结果容易反复重试或直接放弃回答。
    """

    @tool
    def search_campus(query: str) -> str:
        """检索重庆移通学院的校园资料：学校概况、校史校训、校历、报到流程、宿舍、专业、社团、校园生活等。问题涉及本校信息时先调用它。"""
        try:
            return _dump("local", search_local(query))
        except Exception as exc:
            logger.warning("知识库工具检索失败：%s", exc)
            return _dump("local", [], str(exc))

    @tool
    def search_web_news(query: str) -> str:
        """检索互联网公开信息，适合新闻、通知、政策等时效性内容。只在用户开启联网、且问题需要最新信息时调用。"""
        try:
            return _dump("web", search_web(query))
        except Exception as exc:
            logger.warning("联网工具检索失败：%s", exc)
            return _dump("web", [], str(exc))

    return [
        item
        for item, enabled in (
            (search_campus, local_enabled),
            (search_web_news, web_enabled),
        )
        if enabled
    ]
