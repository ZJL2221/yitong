"""手动测试检索效果。

用法：
    uv run python scripts/search.py 下学期什么时候开学
"""

import sys

from yitong.rag.retrieve import search


def main() -> None:
    query = " ".join(sys.argv[1:]) or "下学期什么时候开学"
    results = search(query)

    print(f"查询：{query}")
    print(f"命中 {len(results)} 条\n")

    for i, item in enumerate(results, 1):
        preview = item["text"].replace("\n", " ")[:120]
        print(f"[{i}] {item['source']} 第 {item['chunk']} 块  分数 {item['score']}")
        print(f"    {preview}")
        print()


if __name__ == "__main__":
    main()
