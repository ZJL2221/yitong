"""通过真实 /chat 接口跑评估集：覆盖工具化后的 Agent 路径。

和旧版直接调用检索函数不同，这里走完整的后端链路：
认证 → 选模型 → 模型自己决定是否调用工具 → 生成回答 → 返回来源。

用法：
    # 先启动后端，用管理员账号（不受额度限制）
    $env:YITONG_EVAL_EMAIL="admin@example.com"
    $env:YITONG_EVAL_PASSWORD="..."
    uv run python scripts/evaluate.py            # 全量题库
    uv run python scripts/evaluate.py --smoke    # 固定子集冒烟
    uv run python scripts/evaluate.py --only=q01,q04
    uv run python scripts/evaluate.py 2          # 只跑前 2 题
    uv run python scripts/evaluate.py --web      # 开启联网工具

可选环境变量：
    YITONG_EVAL_BASE_URL  后端地址，默认 http://127.0.0.1:8000
"""

import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

import httpx

from yitong.evaluation import check_answer, check_citation, parse_citations, source_matches

QUESTIONS_PATH = Path("data/eval/questions.json")
RESULTS_DIR = Path("data/eval/results")

# 本地冒烟：覆盖概况、新闻、报到、校历、校园生活、通用问题
SMOKE_IDS = ("q01", "q04", "q07", "q10", "q13", "g02")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="通过 /chat 接口运行评估集")
    parser.add_argument("limit", nargs="?", type=int, default=None, help="只跑前 N 题")
    parser.add_argument("--smoke", action="store_true", help="跑固定子集冒烟")
    parser.add_argument("--only", default="", help="只跑指定题目 ID，逗号分隔")
    parser.add_argument("--web", action="store_true", help="允许模型调用联网工具")
    parser.add_argument(
        "--base-url",
        default=os.getenv("YITONG_EVAL_BASE_URL", "http://127.0.0.1:8000"),
    )
    return parser.parse_args()


def login(client: httpx.Client) -> str:
    email = os.getenv("YITONG_EVAL_EMAIL")
    password = os.getenv("YITONG_EVAL_PASSWORD")
    if not email or not password:
        print("缺少评估账号：请设置 YITONG_EVAL_EMAIL 与 YITONG_EVAL_PASSWORD。")
        raise SystemExit(1)

    response = client.post(
        "/auth/login", data={"username": email, "password": password}
    )
    if response.status_code != 200:
        print(f"登录失败（{response.status_code}）：{response.text}")
        raise SystemExit(1)
    return response.json()["access_token"]


def evaluate_question(
    client: httpx.Client,
    headers: dict[str, str],
    item: dict,
    web: bool,
) -> dict:
    started = time.perf_counter()
    response = client.post(
        "/chat",
        json={"message": item["question"], "web_search": web},
        headers=headers,
        timeout=300.0,
    )
    latency_ms = round((time.perf_counter() - started) * 1000, 1)
    response.raise_for_status()
    data = response.json()

    session_id = data.get("session_id")
    try:
        answer = str(data.get("answer") or "").strip()
        sources = data.get("sources") or []
        hits = [
            {
                "source": str(source.get("title") or ""),
                "text": str(source.get("snippet") or ""),
            }
            for source in sources
            if isinstance(source, dict)
        ]
        actual_sources = [hit["source"] for hit in hits]

        cited = parse_citations(answer)
        expected = item.get("expected_sources", [])
        retrieval_hit = any(source_matches(source, expected) for source in actual_sources)
        answer_ok = check_answer(answer, item)
        citation_ok = (
            check_citation(cited, hits, item) if item["category"] == "campus" else None
        )
        combined = (
            bool(answer_ok and citation_ok)
            if item["category"] == "campus"
            else bool(answer_ok)
        )

        return {
            "id": item["id"],
            "category": item["category"],
            "question": item["question"],
            "expected_sources": expected,
            "actual_sources": actual_sources,
            "cited": sorted(cited),
            "cited_sources": [
                hits[index - 1].get("source", "")
                for index in sorted(cited)
                if 1 <= index <= len(hits)
            ],
            "retrieval_hit": retrieval_hit,
            "answer_ok": answer_ok,
            "citation_ok": citation_ok,
            "combined": combined,
            "answer": answer,
            "latency_ms": latency_ms,
            "provider": data.get("provider", ""),
            "model": data.get("model", ""),
            "error": None,
        }
    finally:
        # 每题用一个新会话，跑完删掉，避免污染评估账号的聊天记录
        if isinstance(session_id, int):
            try:
                client.delete(f"/sessions/{session_id}", headers=headers)
            except httpx.HTTPError:
                pass


def rate(rows: list[dict], key: str) -> tuple[int, int, float]:
    total = len(rows)
    passed = sum(1 for row in rows if row.get(key))
    percent = round(passed / total * 100, 1) if total else 0.0
    return passed, total, percent


def write_report(meta: dict, results: list[dict], suffix: str) -> tuple[Path, Path]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d")
    json_path = RESULTS_DIR / f"{stamp}{suffix}.json"
    md_path = RESULTS_DIR / f"{stamp}{suffix}.md"

    json_path.write_text(
        json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    campus = [row for row in results if row["category"] == "campus"]
    general = [row for row in results if row["category"] == "general"]
    hit = rate(campus, "retrieval_hit")
    answer = rate(campus, "answer_ok")
    citation = rate(campus, "citation_ok")
    combined = rate(campus, "combined")
    general_answer = rate(general, "answer_ok")
    latencies = [row["latency_ms"] for row in results if row.get("latency_ms")]
    avg_latency = round(sum(latencies) / len(latencies), 1) if latencies else 0.0

    lines = [
        f"# 易通 RAG 评估报告（{stamp}{suffix}）",
        "",
        "## 设置",
        "",
        f"- 模型：{meta['provider']} / {meta['model']}",
        f"- 路径：POST /chat（Agent 工具链），联网={meta['web_search']}",
        f"- 题目：{len(campus)} 道校园题，{len(general)} 道通用题（通用题不计入 80% 指标）",
        f"- 平均响应耗时：{avg_latency} ms",
        "",
        "## 汇总",
        "",
        "| 指标 | 结果 | 目标 |",
        "|---|---|---|",
        f"| 检索命中率 | {hit[0]}/{hit[1]}（{hit[2]}%） | — |",
        f"| 答案正确率 | {answer[0]}/{answer[1]}（{answer[2]}%） | — |",
        f"| 引用正确率 | {citation[0]}/{citation[1]}（{citation[2]}%） | — |",
        f"| 答案 + 引用正确率 | {combined[0]}/{combined[1]}（{combined[2]}%） | ≥ 80% |",
        f"| 通用题回答率 | {general_answer[0]}/{general_answer[1]}（{general_answer[2]}%） | 观察项 |",
        "",
        "## 逐题结果",
        "",
        "| ID | 问题 | 检索命中 | 答案 | 引用 | 综合 | 耗时(ms) | 实际来源 |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for row in results:
        actual = "、".join(row["actual_sources"]) or "—"
        citation_mark = "—" if row["citation_ok"] is None else ("✓" if row["citation_ok"] else "✗")
        lines.append(
            f"| {row['id']} | {row['question']} | {'✓' if row['retrieval_hit'] else '✗'} "
            f"| {'✓' if row['answer_ok'] else '✗'} | {citation_mark} "
            f"| {'✓' if row['combined'] else '✗'} | {row.get('latency_ms', '—')} | {actual} |"
        )

    failed = [row for row in campus if not row["combined"]]
    if failed:
        lines += ["", "## 未通过的题", ""]
        for row in failed:
            lines += [
                f"### {row['id']} {row['question']}",
                "",
                f"- 期望来源：{'、'.join(row['expected_sources']) or '—'}",
                f"- 实际来源：{'、'.join(row['actual_sources']) or '—'}",
                f"- 引用编号：{row['cited'] or '无'}",
                f"- 引用指向：{'、'.join(row['cited_sources']) or '—'}",
                f"- 回答：{row['answer'][:500]}",
                "",
            ]

    errors = [row for row in results if row.get("error")]
    if errors:
        lines += ["", "## 运行失败", ""]
        for row in errors:
            lines.append(f"- {row['id']}：{row['error']}")

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main() -> None:
    args = parse_args()
    # 评估题库不随项目发布：包含的题目和期望答案属于内部材料
    if not QUESTIONS_PATH.is_file():
        print(
            f"缺少评估题库：{QUESTIONS_PATH}\n"
            "请按 {id, question, expect_keywords, expect_source} 的格式自备，"
            '文件内容为 {"questions": [...]}。'
        )
        raise SystemExit(1)
    payload = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    items = payload["questions"]

    if args.only:
        only = {value.strip() for value in args.only.split(",") if value.strip()}
        items = [item for item in items if item["id"] in only]
    elif args.smoke:
        items = [item for item in items if item["id"] in SMOKE_IDS]
    elif args.limit:
        items = items[: args.limit]

    with httpx.Client(base_url=args.base_url.rstrip("/")) as client:
        token = login(client)
        headers = {"Authorization": f"Bearer {token}"}
        print(f"后端：{args.base_url}  题目：{len(items)} 道  联网：{args.web}")

        results: list[dict] = []
        provider = ""
        model = ""
        for index, item in enumerate(items, 1):
            print(f"[{index}/{len(items)}] {item['id']} {item['question']}")
            try:
                row = evaluate_question(client, headers, item, args.web)
                provider = row.get("provider") or provider
                model = row.get("model") or model
            except Exception as exc:
                row = {
                    "id": item["id"],
                    "category": item["category"],
                    "question": item["question"],
                    "expected_sources": item.get("expected_sources", []),
                    "actual_sources": [],
                    "cited": [],
                    "cited_sources": [],
                    "retrieval_hit": False,
                    "answer_ok": False,
                    "citation_ok": None if item["category"] == "general" else False,
                    "combined": False,
                    "answer": "",
                    "latency_ms": None,
                    "provider": "",
                    "model": "",
                    "error": str(exc),
                }
            results.append(row)
            if row["error"] is None:
                print(
                    f"    命中={row['retrieval_hit']} 答案={row['answer_ok']} "
                    f"引用={row['citation_ok']} 综合={row['combined']} "
                    f"耗时={row['latency_ms']}ms"
                )
            else:
                print(f"    失败：{row['error']}")

    suffix = "-web" if args.web else ""
    if args.smoke:
        suffix += "-local-smoke"
    meta = {
        "evaluated_at": datetime.now().isoformat(timespec="seconds"),
        "provider": provider or "unknown",
        "model": model or "unknown",
        "endpoint": "/chat",
        "web_search": args.web,
        "base_url": args.base_url,
    }
    json_path, md_path = write_report(meta, results, suffix)
    print(f"\n结果：{json_path}")
    print(f"报告：{md_path}")


if __name__ == "__main__":
    main()
