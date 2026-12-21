"""手动测试联网搜索。

用法：
    uv run python scripts/web_search.py 重庆移通学院 校训
"""

import sys

from yitong.rag.web_search import search_web


def main() -> None:
    query = " ".join(sys.argv[1:]) or "重庆移通学院 校训"
    results = search_web(query)

    print(f"查询：{query}")
    print(f"命中 {len(results)} 条\n")

    for index, item in enumerate(results, 1):
        print(f"[{index}] {item['title']}")
        print(f"    {item['url']}")
        print(f"    {item['snippet'][:140]}")
        print()


if __name__ == "__main__":
    main()
