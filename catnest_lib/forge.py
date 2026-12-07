"""Cross-context forge & MDL description-length accounting for canon graphs.

Measures objective model description length L(Model) on exported contract prose
(above ``## 参考``) and samples cross-branch node groups for deletion tests and
cross-context abstraction contraction.
"""

from __future__ import annotations

import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

from .intent_graph import IntentGraph, _contract, _normalize_node_arg

SENTENCE_SPLIT_RE = re.compile(r"[。！？!?；;\n]+")
WS_RE = re.compile(r"\s+")


def _top_branch(path: str) -> str:
    rel = Path(path).relative_to("canon")
    return rel.parts[0] if len(rel.parts) > 1 else "root"


def _measure_node(graph: IntentGraph, atom: dict) -> dict:
    body = _contract(atom).strip()
    chars = len(WS_RE.sub("", body))
    raw_bytes = len(body.encode("utf-8"))
    sentences = [s.strip() for s in SENTENCE_SPLIT_RE.split(body) if s.strip()]
    is_index = Path(atom["path"]).name == "INDEX.md"
    return {
        "id": atom["id"],
        "title": atom.get("title") or atom["id"],
        "path": atom["path"],
        "branch": _top_branch(atom["path"]),
        "is_index": is_index,
        "chars": chars,
        "bytes": raw_bytes,
        "sentences": len(sentences),
        "body": body,
    }


def _collect_metrics(graph: IntentGraph) -> list[dict]:
    return [_measure_node(graph, atom) for atom in graph.atoms]


def _pick_cross_branch(
    metrics: list[dict],
    k: int,
    seed: int | None,
    include_index: bool,
) -> list[dict]:
    pool = metrics if include_index else [m for m in metrics if not m["is_index"]]
    if not pool:
        pool = list(metrics)
    if k <= 0 or not pool:
        return []

    rng = random.Random(seed)
    by_branch: dict[str, list[dict]] = defaultdict(list)
    for item in pool:
        by_branch[item["branch"]].append(item)

    branches = sorted(by_branch.keys())
    rng.shuffle(branches)

    picked: list[dict] = []
    picked_ids: set[str] = set()
    # First pass: at most one node per top-level branch to force cross-context collision.
    for br in branches:
        if len(picked) >= k:
            break
        candidates = sorted(by_branch[br], key=lambda m: m["id"])
        choice = rng.choice(candidates)
        picked.append(choice)
        picked_ids.add(choice["id"])

    # Second pass: fill remaining slots if k exceeds distinct branch count.
    if len(picked) < k:
        rest = sorted(
            [m for m in pool if m["id"] not in picked_ids],
            key=lambda m: m["id"],
        )
        rng.shuffle(rest)
        picked.extend(rest[: k - len(picked)])

    return picked


def _render_stats(metrics: list[dict]) -> str:
    total_chars = sum(m["chars"] for m in metrics)
    total_bytes = sum(m["bytes"] for m in metrics)
    leaves = [m for m in metrics if not m["is_index"]]
    indexes = [m for m in metrics if m["is_index"]]

    by_branch: dict[str, list[dict]] = defaultdict(list)
    for m in metrics:
        by_branch[m["branch"]].append(m)

    lines = [
        "# 全窝净描述长度账 L(Model)",
        f"- 总节点：{len(metrics)}（目录页 {len(indexes)} / 叶子 {len(leaves)}）",
        f"- 总净字符数 L_total：{total_chars}（正文 UTF-8：{total_bytes} B，不含 `## 参考`）",
        "",
        "## 按分支分布",
    ]
    for br in sorted(by_branch, key=lambda b: -sum(m["chars"] for m in by_branch[b])):
        items = by_branch[br]
        br_chars = sum(m["chars"] for m in items)
        lines.append(f"- `{br}`：{len(items)} 页，L = {br_chars}")

    if leaves:
        fat = sorted(leaves, key=lambda m: (-m["chars"], m["id"]))[:5]
        thin = sorted(leaves, key=lambda m: (m["chars"], m["id"]))[:5]
        lines.append("")
        lines.append("## 肥大叶子 Top-5（优先检查可删冗余或是否该分形再裂）")
        for m in fat:
            lines.append(f"- `[{m['id']}]` L={m['chars']}（{m['sentences']} 句）· {m['path']}")
        lines.append("")
        lines.append("## 偏薄叶子 Top-5（优先用 1–4 关独立考题检是否有损丢失）")
        for m in thin:
            lines.append(f"- `[{m['id']}]` L={m['chars']}（{m['sentences']} 句）· {m['path']}")
    return "\n".join(lines)


def _render_forge_packet(
    selected: list[dict],
    total_chars: int,
    seed: int | None,
) -> str:
    l_before = sum(m["chars"] for m in selected)
    branches = sorted({m["branch"] for m in selected})
    lines = [
        "# 交叉火炼包（Deletion Test + Cross-Context Contraction）",
        f"- 炉内节点：{len(selected)} 个（覆盖 {len(branches)} 个分支：{', '.join(branches)}）",
        f"- 炼前炉内净长度 L_before：{l_before} 字符（全窝 L_total：{total_chars} 字符）",
    ]
    if seed is not None:
        lines.append(f"- 抽样种子：seed={seed}")
    lines.extend([
        "",
        "## 交叉火炼清单（只存浪花，不抄流水）",
        "1. **只留浪花**：能靠 `grep` 或读单文件看懂的直白实现与码表直接删；只留跨文件路线、兜底链、隐形约定与历史裂缝。",
        "2. **路径水位与防悬置**：沿根走到此页已可推导出的话（淹在水下）直接删；上游没呼唤、下游也没消费的孤儿细节（飘在半空）直接删或下沉。",
        "3. **跨分支交叉坍缩**：对比下方不同分支节点——凡显露共同模式的，抽出抽象上提到公共父层，子页只留「套用抽象 + 本地偏差」；源码未收口的同步记入 `open/`。",
        f"4. **复算净长度变化**：炼完后重跑 `catnest forge --nodes {','.join(m['id'] for m in selected)}` 对比 `L_before = {l_before}` → `L_after`（前提：不丢任何真实路线或边界）。",
        "",
        "---",
    ])
    for m in selected:
        lines.extend([
            "",
            f"## [{m['id']}] {m['title']}  (`{m['path']}` | branch=`{m['branch']}` | L={m['chars']} | {m['sentences']} 句)",
            "",
            m["body"] or "（空正文）",
        ])
    return "\n".join(lines)


def cmd_forge(root: Path, args) -> int:
    try:
        graph = IntentGraph(root)
    except ValueError as err:
        print(f"错误：{err}", file=sys.stderr)
        return 2

    metrics = _collect_metrics(graph)
    if not metrics:
        print("canon/ 里没有可用节点。", file=sys.stderr)
        return 2

    if args.stats:
        if args.json:
            payload = {
                "total_nodes": len(metrics),
                "total_chars": sum(m["chars"] for m in metrics),
                "total_bytes": sum(m["bytes"] for m in metrics),
                "nodes": [{k: v for k, v in m.items() if k != "body"} for m in metrics],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(_render_stats(metrics))
        return 0

    by_id = {m["id"]: m for m in metrics}
    if args.nodes:
        raw_ids = [s.strip() for s in re.split(r"[,，\s]+", args.nodes) if s.strip()]
        selected: list[dict] = []
        seen: set[str] = set()
        for raw in raw_ids:
            try:
                nid = _normalize_node_arg(graph, raw)
            except ValueError:
                print(f"找不到节点：{raw}", file=sys.stderr)
                return 2
            if nid not in by_id:
                print(f"找不到节点：{raw}", file=sys.stderr)
                return 2
            if nid not in seen:
                selected.append(by_id[nid])
                seen.add(nid)
    else:
        selected = _pick_cross_branch(
            metrics,
            k=max(1, int(args.k)),
            seed=args.seed,
            include_index=bool(args.include_index),
        )

    total_chars = sum(m["chars"] for m in metrics)
    if args.json:
        payload = {
            "seed": args.seed,
            "total_chars": total_chars,
            "l_before": sum(m["chars"] for m in selected),
            "branches": sorted({m["branch"] for m in selected}),
            "selected": selected,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(_render_forge_packet(selected, total_chars, args.seed))
    return 0
