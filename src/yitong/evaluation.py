"""评估用的纯函数：引用解析、答案关键词检查。"""

import re

CITATION = re.compile(r"(?:\[|【)\s*(\d+(?:\s*[,，、\-–]\s*\d+)*)\s*(?:\]|】)")


def parse_citations(text: str) -> set[int]:
    """把回答里的 [1]、[1][2]、[1,2]、[1-3] 解析成编号集合。"""
    found: set[int] = set()

    for match in CITATION.finditer(text):
        for part in re.split(r"[,，、]", match.group(1)):
            pieces = re.split(r"[-–]", part)
            try:
                start = int(pieces[0].strip())
            except ValueError:
                continue

            if len(pieces) == 1:
                found.add(start)
                continue

            try:
                end = int(pieces[1].strip())
            except ValueError:
                continue
            if end >= start:
                found.update(range(start, end + 1))

    return found


def _normalize_path(value: str) -> str:
    return value.replace("\\", "/").strip().lstrip("/").lower()


def source_matches(source: str, expected: list[str]) -> bool:
    """来源匹配允许前缀差异。

    文档上传时可以放在任意目录下（例如 测试/学校概况/校徽校训.md），
    评估集的期望来源通常只写 学校概况/校徽校训.md，所以按后缀匹配。
    """
    actual = _normalize_path(source)
    for target in (_normalize_path(item) for item in expected):
        if not target:
            continue
        if actual == target or actual.endswith("/" + target):
            return True
    return False


def flatten_keywords(item: dict) -> list[str]:
    """把 all 关键词和 any 分组摊平，用于检查引用片段是否包含事实。"""
    values = list(item.get("keywords", []))
    for group in item.get("keywords_any", []):
        values.extend(group)
    return values


def check_answer(answer: str, item: dict) -> bool:
    """答案必须包含全部 keywords，并且每个 keywords_any 分组至少命中一个。"""
    if not answer:
        return False

    if any(keyword not in answer for keyword in item.get("keywords", [])):
        return False

    for group in item.get("keywords_any", []):
        if not any(keyword in answer for keyword in group):
            return False

    return True


def check_citation(cited: set[int], hits: list[dict], item: dict) -> bool:
    """至少一个引用编号指向期望来源，且该片段包含题目要求的事实关键词。"""
    expected = set(item.get("expected_sources", []))
    if not cited or not expected:
        return False

    keywords = flatten_keywords(item)
    for index in cited:
        if not 1 <= index <= len(hits):
            continue
        hit = hits[index - 1]
        text = hit.get("text") or ""
        if source_matches(str(hit.get("source") or ""), expected) and any(
            keyword in text for keyword in keywords
        ):
            return True

    return False
