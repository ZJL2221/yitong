"""评估纯函数测试：不连数据库、不调模型。"""

from yitong.evaluation import (
    check_answer,
    check_citation,
    parse_citations,
    source_matches,
)


def test_parse_citations_variants():
    assert parse_citations("见 [1] 和 [2][3]") == {1, 2, 3}
    assert parse_citations("参考【4】") == {4}
    assert parse_citations("[1-3]") == {1, 2, 3}
    assert parse_citations("[1,2]") == {1, 2}
    assert parse_citations("没有引用") == set()


def test_check_answer_requires_all_and_any():
    item = {"keywords": ["乐教"], "keywords_any": [["五年", "第五年"]]}

    assert check_answer("校训是乐教，连续第五年", item) is True
    assert check_answer("校训是乐教", item) is False
    assert check_answer("连续第五年", item) is False


def test_check_citation_points_to_expected_source():
    hits = [
        {"source": "a.md", "text": "校训是乐教乐学"},
        {"source": "b.md", "text": "其他内容"},
    ]
    item = {"expected_sources": ["a.md"], "keywords": ["乐教"]}

    assert check_citation({1}, hits, item) is True
    assert check_citation({2}, hits, item) is False
    assert check_citation(set(), hits, item) is False


def test_source_matches_allows_directory_prefix():
    assert source_matches("测试/学校概况/校徽校训.md", ["学校概况/校徽校训.md"]) is True
    assert source_matches("学校概况/校徽校训.md", ["学校概况/校徽校训.md"]) is True
    assert source_matches("测试/学校概况/学校简介.md", ["学校概况/校徽校训.md"]) is False
