"""results/ の計測結果を Markdown の表にまとめる。使い方: python summarize.py [結果のフォルダ]"""
import collections, json, sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "results")


def groups(name, key):
    found = collections.defaultdict(list)
    for path in sorted((ROOT / name).glob("*.json")):
        for row in json.loads(path.read_text()):
            found[key(row)].append(row)
    return sorted(found.items(), key=str)


def counts(rows, value):
    return "、".join(f"{k} {n}回" for k, n in sorted(collections.Counter(str(value(r)) for r in rows).items()))


def span(rows, value, digits=0):
    values = [round(value(r), digits) for r in rows]
    low, high = (f"{v:.{digits}f}" for v in (min(values), max(values)))
    return low if low == high else f"{low}–{high}"


def table(title, head, rows):
    print(f"\n### {title}\n\n| {' | '.join(head)} |\n|{'---|' * len(head)}")
    for row in rows:
        print(f"| {' | '.join(map(str, row))} |")


table("resume: 3つの場面での再開", ["場面", "対象", "試行", "再開した操作", "コマンドの開始回数", "kill後7秒の記録", "kill後の要求数", "エラー"],
      [(s, a, len(v), counts(v, lambda r: r["resumed_by"]), span(v, lambda r: r["starts"]), counts(v, lambda r: "→".join(r["effect_after_kill"]) or "なし"),
        span(v, lambda r: r["llm_requests_after_kill"]), sum("error" in r for r in v)) for (s, a), v in groups("resume", lambda r: (r["scene"], r["agent"]))])

table("compact: 圧縮の途中と直後での再開", ["場面", "対象", "試行", "再開した操作", "完了", "同じ手の実行が2回以上あった試行", "kill後の圧縮要求", "エラー"],
      [(s, a, len(v), counts(v, lambda r: r["resumed_by"]), sum(r["finished"] for r in v), sum(bool(r["repeated_steps"]) for r in v),
        span(v, lambda r: r["compactions_after_kill"]), sum("error" in r for r in v)) for (s, a), v in groups("compact", lambda r: (r["scene"], r["agent"]))])

for kind, label in (("0", "killなし"), ("4", "kill 4回"), ("limit", "killなし、窓を超えた要求を400で拒否")):
    table(f"long: 260手、{label}", ["窓", "対象", "試行", "完了", "入力合計 (100万)", "最大入力", "圧縮要求", "超過", "2回以上実行した手", "抜けた手", "最初の指示を含む要求の割合", "保存量 (MB)", "最大RSS (MB)"],
          [(w, a, len(v), sum(r["finished"] for r in v), span(v, lambda r: r["input_tokens_work"] / 1e6, 1), span(v, lambda r: r["max_tokens"]), span(v, lambda r: r["compaction_requests"]),
            span(v, lambda r: r["overflows"]), span(v, lambda r: len(r["repeated_steps"])), span(v, lambda r: len(r["missing_steps"])),
            span(v, lambda r: r["requests_with_first_instruction"] / r["llm_requests"], 2), span(v, lambda r: r["store_bytes"] / 1e6, 1), span(v, lambda r: max(x[1] or 0 for x in r["rss_mb"])))
           for (k, w, a), v in groups("long", lambda r: ("limit" if r["hard_limit"] else str(r["kills"]), r["window"], r["agent"])) if k == kind])
