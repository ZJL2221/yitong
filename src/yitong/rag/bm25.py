"""中文切词：字符二元组，不依赖分词库。

索引和查询都用这一套切法：PostgreSQL 全文检索的 search_text 由它生成。
"""

import re

_CJK = re.compile(r"[\u4e00-\u9fff]+")
_WORD = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """中文切成 2-gram，英文和数字按词切。

    没有 jieba 也能让「校训」「移通」这类短查询命中；
    代价是索引会比按词切稍大，校园知识库这个量级可以接受。
    """
    text = text.lower()
    tokens: list[str] = []

    for run in _CJK.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))

    tokens.extend(_WORD.findall(text))
    return tokens
