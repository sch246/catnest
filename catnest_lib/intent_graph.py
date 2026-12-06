"""Canon intent graph: fractal pages, one-hop bundles, read-only queries.

New canon layout::

    canon/INDEX.md          root composite page
    canon/POLL.md           direct leaf under the root
    canon/aa/INDEX.md       child composite; parent comes from the path
    canon/aa/bb.md          leaf under canon/aa

Every new page is ``# title`` followed by ``<!-- id: X -->``. The body from
the marker to the first level-2 heading is the exported contract; ``## 参考``
holds parse metadata and ``## 分工`` is navigation only. Files with legacy
``### [ID]`` atoms keep their explicit ``- **上级**`` and their old bundle
behavior, so existing dens stay valid.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

from . import normalize_repo_path, parse_canon_atoms, parse_doc_items, split_atom_ids, state_dir

PRODUCTION_MARKER = "/src/main/java/"
LEGACY_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")
LEGACY_SOURCE_RE = re.compile(
    r"(?i)\.(?:java|kt|kts|py|ts|tsx|js|jsx|vue|go|rs|c|cc|cpp|h|hpp|cs|rb|php|scala|sh)\b"
    r"|(?:tests?|probes)/"
)
LEGACY_META_RE = re.compile(
    r"^\s*(?:-\s*)?(?:\*\*)?"
    r"(性质|断言|别名|锚点|证据|来由|碰撞|死亡条件|物化|上级|依赖|scope|作用域|测试|源码|旧代码)"
    r"(?:\*\*)?\s*[：:]",
    re.I,
)


class IntentGraph:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.atoms = parse_canon_atoms(self.root)
        self.by_id = {a["id"]: a for a in self.atoms}
        self.by_path = {a["path"]: a["id"] for a in self.atoms}

        seen: dict[str, list[dict]] = {}
        for atom in self.atoms:
            seen.setdefault(atom["id"], []).append(atom)
        duplicate = sorted(i for i, group in seen.items() if len(group) > 1)
        if duplicate:
            raise ValueError(f"duplicate atom id: {', '.join(duplicate)}")

        for atom in self.atoms:
            deps = atom.get("dependencies") or []
            if atom["id"] in deps:
                raise ValueError(f"[{atom['id']}] depends on itself")
            for dep in deps:
                if dep not in self.by_id:
                    raise ValueError(
                        f"[{atom['id']}] unknown 依赖 {dep!r}"
                    )
            if atom.get("format") != "page":
                for parent in atom.get("parents") or []:
                    if parent not in self.by_id:
                        raise ValueError(
                            f"[{atom['id']}] unknown 上级 {parent!r}"
                        )

        self.parent_of: dict[str, str | None] = {}
        for atom in self.atoms:
            if atom.get("format") == "page":
                parent = self._page_parent(atom)
            else:
                parent = atom.get("parent")
            self.parent_of[atom["id"]] = parent

        self._reject_parent_cycles()

        self.children: dict[str, list[str]] = defaultdict(list)
        self.roots: list[str] = []
        for atom in self.atoms:
            parent = self.parent_of[atom["id"]]
            if parent:
                self.children[parent].append(atom["id"])
            else:
                self.roots.append(atom["id"])

    # -- new-page tree -------------------------------------------------
    def _page_parent(self, atom: dict) -> str | None:
        """Parent is the enclosing ``INDEX.md``; a missing one is an orphan.

        A nested page never climbs past its own directory to the root: the
        directory structure is the tree, so a missing intermediate INDEX.md
        has to fail loudly instead of silently re-parenting.
        """
        rel = Path(atom["path"]).relative_to("canon")
        parts = rel.parts
        if len(parts) == 1 and parts[0] == "INDEX.md":
            return None
        parent_dir = parts[:-2] if parts[-1] == "INDEX.md" else parts[:-1]
        if parent_dir:
            index = "canon/" + "/".join(parent_dir) + "/INDEX.md"
            if index not in self.by_path:
                raise ValueError(
                    f"orphan canon page {atom['path']}: missing {index}"
                )
            return self.by_path[index]
        return self.by_path.get("canon/INDEX.md")

    def _reject_parent_cycles(self) -> None:
        for start in self.by_id:
            seen: set[str] = set()
            current: str | None = start
            while current:
                if current in seen:
                    raise ValueError(f"canon parent cycle involving [{current}]")
                seen.add(current)
                current = self.parent_of.get(current)

    # -- queries -------------------------------------------------------
    def descendants(self, node: str) -> list[str]:
        out: list[str] = []
        stack = list(self.children.get(node, []))
        while stack:
            cur = stack.pop()
            out.append(cur)
            stack.extend(self.children.get(cur, []))
        return out

    def direct_dependents(self, node: str) -> list[str]:
        return sorted(a["id"] for a in self.atoms if node in (a.get("dependencies") or []))

    def _dependent_closure(self, seeds: set[str], excluded: set[str]) -> list[str]:
        """Reverse-dependency closure beyond ``seeds``, never reporting ``excluded``."""
        seen = set(excluded) | set(seeds)
        frontier = set(seeds)
        out: list[str] = []
        while frontier:
            following = {
                atom["id"]
                for atom in self.atoms
                if atom["id"] not in seen
                and any(dep in frontier for dep in (atom.get("dependencies") or []))
            }
            out.extend(following)
            seen.update(following)
            frontier = following
        return sorted(out)

    def indirect_dependents(self, node: str) -> list[str]:
        """Every atom reachable through dependency edges beyond one hop."""
        direct = set(self.direct_dependents(node))
        return self._dependent_closure(direct, {node} | direct)

    def _render_subtree(self, node: str) -> list[str]:
        lines: list[str] = []
        stack = [(node, 0)]
        seen: set[str] = set()
        while stack:
            current, depth = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            lines.append(f"{'  ' * depth}{_atom_line(self, current)}")
            for child in reversed(sorted(self.children.get(current, []))):
                stack.append((child, depth + 1))
        return lines


# -- small shared helpers ---------------------------------------------
def _strip_line_suffix(path: str) -> str:
    return re.sub(r"[#:](?:L)?\d+(?:-(?:L)?\d+)?$", "", path.strip())


def _anchor_path(anchor: dict) -> str:
    return normalize_repo_path(_strip_line_suffix(anchor["path"]))


def _node_title(graph: IntentGraph, node: str) -> str:
    return f"[{node}] {graph.by_id[node]['title']}"


def _atom_line(graph: IntentGraph, node: str) -> str:
    return f"- {_node_title(graph, node)}"


def _section(graph: IntentGraph, label: str, nodes: list[str]) -> list[str]:
    lines = [f"{label}（{len(nodes)}）：" + ("无" if not nodes else "")]
    lines += [_atom_line(graph, node) for node in nodes]
    return lines


def _emit(lines: list[str]) -> None:
    for line in lines:
        print(line)


def _normalize_node_arg(graph: IntentGraph, value: str) -> str:
    raw = value.strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1].strip()
    if raw in graph.by_id:
        return raw
    if raw in graph.by_path:
        return graph.by_path[raw]
    ids = split_atom_ids(raw)
    if len(ids) == 1:
        return ids[0]
    raise ValueError(f"unknown canon id or path: {value}")


def _looks_like_path(value: str) -> bool:
    raw = _strip_line_suffix(value)
    return "/" in raw or "\\" in raw or "." in Path(raw).name


def _production_java(path: str) -> bool:
    return path.endswith(".java") and PRODUCTION_MARKER in f"/{path}"


def _scope_matches(path: str, pattern: str) -> bool:
    return fnmatch.fnmatch(path, pattern)


# -- tree --------------------------------------------------------------
def cmd_tree(root: Path, args) -> int:
    graph = IntentGraph(root)
    node = getattr(args, "node", None)
    if node:
        nid = _normalize_node_arg(graph, node)
        if nid not in graph.by_id:
            raise ValueError(f"unknown canon id: {node}")
        print(f"节点 [{nid}]")
        _emit(graph._render_subtree(nid))
        return 0
    roots = sorted(graph.roots)
    if not roots:
        print("没有 canon 意图")
        return 0
    print(f"根节点（{len(roots)}）：")
    for rid in roots:
        _emit([_atom_line(graph, rid), *graph._render_subtree(rid)[1:]])
    return 0


# -- impact ------------------------------------------------------------
def _card_lines(graph: IntentGraph, nodes: set[str] | None = None) -> list[str]:
    rows = []
    for card in parse_doc_items(graph.root, "open"):
        links = card["related"]
        if nodes is not None and nodes.isdisjoint(links):
            continue
        label = "、".join(f"[{i}]" if i in graph.by_id else f"[{i}：节点不存在]" for i in links)
        rows.append(f"- {label or '未关联'} {card['title']} · {card['path']}")
    return [f"意图差异（{len(rows)}，不属于现状契约）：", *rows]


def cmd_review(root: Path, args) -> int:
    graph = IntentGraph(root)
    node = _normalize_node_arg(graph, args.node) if args.node else None
    if node is not None and node not in graph.by_id:
        raise ValueError(f"unknown canon id: {node}")
    _emit(_card_lines(graph, {node} if node else None))
    return 0


def _impact_atom(graph: IntentGraph, node: str) -> list[str]:
    direct = graph.direct_dependents(node)
    indirect = graph.indirect_dependents(node)
    return [
        _node_title(graph, node),
        *_section(graph, "直接依赖者", direct),
        *_section(graph, "传递依赖者", indirect),
        *_card_lines(graph, {node, *direct, *indirect}),
    ]


def _impact_file(graph: IntentGraph, target: str) -> list[str]:
    norm = normalize_repo_path(_strip_line_suffix(target))
    mapped_ids = [
        atom["id"]
        for atom in graph.atoms
        if norm in {_anchor_path(anchor) for anchor in (atom.get("mapped") or [])}
    ]
    lines = [f"[{target}]"]
    if not mapped_ids:
        in_scope = sorted({
            atom["id"]
            for atom in graph.atoms
            for pattern in (atom.get("scopes") or [])
            if _scope_matches(norm, pattern)
        })
        lines.append(
            "状态：未映射（在声明 scope 内）" if in_scope
            else "状态：未映射（不在声明 scope 内）"
        )
        return lines

    consumers = sorted({
        atom["id"]
        for atom in graph.atoms
        if any(dep in mapped_ids for dep in (atom.get("dependencies") or []))
    })
    transitive = graph._dependent_closure(set(consumers), set(mapped_ids) | set(consumers))
    lines.append(f"状态：已映射（{len(mapped_ids)} 个节点）")
    lines += _section(graph, "映射节点", mapped_ids)
    lines += _section(graph, "直接消费者", consumers)
    lines += _section(graph, "传递消费者", transitive)
    return lines + _card_lines(graph, {*mapped_ids, *consumers, *transitive})


def cmd_impact(root: Path, args) -> int:
    graph = IntentGraph(root)
    target = args.target.strip()
    nid = None
    try:
        nid = _normalize_node_arg(graph, target)
    except ValueError:
        pass
    if nid and nid in graph.by_id:
        lines = _impact_atom(graph, nid)
    elif _looks_like_path(target):
        lines = _impact_file(graph, target)
    else:
        raise ValueError(f"unknown canon id or path: {target}")
    _emit(lines)
    return 0


# -- bundle ------------------------------------------------------------
def _legacy_contract(atom: dict) -> str:
    assertion = (atom.get("assertion_text") or "").strip()
    if not atom.get("has_assertion") or not assertion:
        raise ValueError(
            f"[{atom['id']}] in {atom['path']} is missing `- **断言**：`; "
            "cannot build a blind bundle"
        )
    lines = (atom.get("body") or "").splitlines()
    kept: list[str] = []
    skip_indent: int | None = None
    problems: list[tuple[int, str]] = []
    for number, line in enumerate(lines, 1):
        if number == 1 and line.startswith("###"):
            continue
        indent = len(line) - len(line.lstrip())
        if LEGACY_META_RE.match(line):
            skip_indent = indent
            continue
        if skip_indent is not None:
            if not line.strip():
                continue
            if indent > skip_indent:
                continue
            skip_indent = None
        if LEGACY_FENCE_RE.match(line) or LEGACY_SOURCE_RE.search(line):
            problems.append((number, line.strip()))
            continue
        kept.append(line.rstrip())
    if problems:
        number, text = problems[0]
        raise ValueError(
            f"[{atom['id']}] in {atom['path']} free body leaks source/test paths or "
            f"fenced code block; blind bundle fails closed: body line {number}: {text[:160]!r}"
        )
    free = "\n".join(kept).strip()
    return f"断言：{assertion}" + (f"\n\n{free}" if free else "")


def _contract(atom: dict) -> str:
    if atom.get("format") == "page":
        contract = atom.get("contract") or ""
        if not contract.strip():
            raise ValueError(
                f"[{atom['id']}] in {atom['path']} has an empty contract; "
                "cannot build a blind bundle"
            )
        return contract
    return _legacy_contract(atom)


def bundle(root: Path, node: str) -> tuple[str, dict[str, str]]:
    graph = IntentGraph(root)
    nid = _normalize_node_arg(graph, node)
    if nid not in graph.by_id:
        raise ValueError(f"unknown canon id: {node}")

    order = [nid] + [d for d in (graph.by_id[nid].get("dependencies") or []) if d != nid]
    blocks: list[str] = []
    locks: dict[str, str] = {}
    for atom_id in dict.fromkeys(order):
        contract = _contract(graph.by_id[atom_id])
        # Stable ID only: no title, path, evidence or scope may churn the pack.
        blocks.append(f"### [{atom_id}]\n\n{contract}")
        locks[atom_id] = hashlib.sha256(contract.encode("utf-8")).hexdigest()
    return "\n\n".join(blocks).rstrip() + "\n", locks


# -- coverage ----------------------------------------------------------
def _git(repo: Path, *args: str) -> str | None:
    try:
        run = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    return run.stdout if run.returncode == 0 else None


def _paths_at_commit(repo_root: Path, commit: str) -> list[str]:
    """The denominator is the committed tree, never the mutable worktree."""
    listing = _git(repo_root, "ls-tree", "-rz", "--name-only", commit)
    if listing is None:
        raise ValueError(f"cannot list repository tree at {commit!r}")
    return [path for path in listing.split("\0") if path]


def _open_files(root: Path) -> list[Path]:
    return sorted((root / "open").rglob("*.md"))


def cmd_coverage(root: Path, args) -> int:
    graph = IntentGraph(root)
    repo_arg = getattr(args, "repo", None) or "."
    ref = getattr(args, "ref", None) or "HEAD"
    repo_root = Path(repo_arg)
    if not repo_root.is_absolute():
        repo_root = Path(root) / repo_root
    repo_root = repo_root.resolve()
    top = _git(repo_root, "rev-parse", "--show-toplevel")
    if top:
        repo_root = Path(top.strip())
    if not repo_root.is_dir():
        raise ValueError(f"not a repository directory: {repo_root}")

    warnings: list[str] = []
    head = _git(repo_root, "rev-parse", "HEAD")
    if head is None:
        raise ValueError(f"{repo_root}: not a git worktree; coverage needs a commit")
    selected = _git(repo_root, "rev-parse", ref)
    if selected is None:
        raise ValueError(f"unknown coverage ref: {ref!r}")
    commit = selected.strip()
    if commit != head.strip():
        warnings.append(f"索引 {ref}@{commit[:12]}（当前 HEAD 是 {head.strip()[:12]}）")

    all_paths = _paths_at_commit(repo_root, commit)
    all_set = set(all_paths)
    production = sorted(p for p in all_paths if _production_java(p))
    production_set = set(production)

    anchor_paths: dict[str, list[dict]] = defaultdict(list)
    for atom in graph.atoms:
        for anchor in atom.get("mapped") or []:
            anchor_paths[_anchor_path(anchor)].append(anchor)

    scope_entries = [
        (atom["id"], pattern)
        for atom in graph.atoms
        for pattern in (atom.get("scopes") or [])
    ]
    matched_scopes: set[tuple[str, str]] = set()
    anchored = scoped = unmapped_in = unmapped_out = 0
    code_detail: list[dict] = []
    for path in production:
        anchored_here = bool(anchor_paths.get(path))
        hits = [entry for entry in scope_entries if _scope_matches(path, entry[1])]
        matched_scopes.update(hits)
        if anchored_here:
            anchored += 1
        if hits:
            scoped += 1
        if not anchored_here:
            if hits:
                unmapped_in += 1
            else:
                unmapped_out += 1
        code_detail.append({
            "path": path,
            "anchored": anchored_here,
            "scoped": bool(hits),
            "scope_atoms": sorted({atom_id for atom_id, _ in hits}),
            "anchors": [
                {"start": anchor["start"], "end": anchor["end"]}
                for anchor in anchor_paths.get(path, [])
            ],
        })

    outside = sorted(p for p in anchor_paths if p not in all_set)
    non_production = sorted(p for p in anchor_paths if p in all_set and p not in production_set)

    canon_total = len(graph.atoms)
    canon_anchored = 0
    canon_scope_only = 0
    for atom in graph.atoms:
        mapped = [_anchor_path(anchor) for anchor in (atom.get("mapped") or [])]
        if any(p in production_set for p in mapped):
            canon_anchored += 1
        elif atom.get("scopes"):
            canon_scope_only += 1
    open_files = _open_files(root)
    open_total = len(open_files)
    intent_total = canon_total + open_total
    dangling = sorted(matched for matched in scope_entries if matched not in matched_scopes)

    counts = {
        "total": intent_total,
        "covered": canon_anchored,
        "uncovered": intent_total - canon_anchored,
        "canon_total": canon_total,
        "canon_anchored": canon_anchored,
        "canon_unmapped": canon_total - canon_anchored,
        "canon_scope_only": canon_scope_only,
        "open_total": open_total,
        "open_uncovered": open_total,
        "code_total": len(production),
        "code_scoped": scoped,
        "code_anchored": anchored,
        "code_unmapped": len(production) - anchored,
        "code_out_of_scope": len(production) - scoped,
        "code_unmapped_in_scope": unmapped_in,
        "code_unmapped_out_of_scope": unmapped_out,
        "dangling_scopes": len(dangling),
        "anchors_outside_tree": len(outside),
        "anchors_non_production": len(non_production),
    }
    detail = {
        "kind": "coverage-detail",
        "ref": ref,
        "commit": commit,
        "repo": str(repo_root),
        "counts": counts,
        "code_files": code_detail,
        "open_items": [str(path.relative_to(root)) for path in open_files],
        "dangling_scopes": [{"atom": atom_id, "scope": scope} for atom_id, scope in dangling],
        "anchors": {"outside_tree": outside, "non_production": non_production},
    }
    safe_ref = re.sub(r"[^A-Za-z0-9_.-]+", "-", ref) or "ref"
    repo_tag = hashlib.sha1(str(repo_root).encode("utf-8")).hexdigest()[:8]
    cache_path = state_dir(root) / f"coverage-{safe_ref}-{repo_tag}.json"
    cache_path.write_text(json.dumps(detail, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cache_rel = cache_path.relative_to(root)

    pct = round(canon_anchored * 100 / intent_total) if intent_total else 0
    print(f"覆盖：{ref}@{commit[:12]}（{repo_root}）")
    if not intent_total:
        print("意图覆盖：没有 canon/open 意图")
    else:
        print(
            f"意图覆盖：{canon_anchored}/{intent_total}（{pct}%）；"
            f"canon {canon_anchored}/{canon_total}，open 0/{open_total}"
        )
    if not production:
        print("代码覆盖：仓库没有 production Java 文件")
    else:
        print(
            f"代码覆盖：{anchored}/{len(production)} 个 production Java 有证据；"
            f"scope 命中 {scoped}/{len(production)}，"
            f"scope 内无证据 {unmapped_in}，scope 外无证据 {unmapped_out}"
        )
    if canon_scope_only:
        print(f"只有 scope 没有证据：{canon_scope_only} 个意图")
    if dangling:
        print(f"失效 scope：{len(dangling)} 条（详见 JSON）")
    if outside:
        print(f"仓库树外证据：{len(outside)} 条（详见 JSON）")
    if non_production:
        print(f"非 production Java 证据：{len(non_production)} 条（详见 JSON）")
    for warning in warnings:
        print(f"提示：{warning}")
    print(f"缓存：{cache_rel}")
    print("说明：scope 不是证据；只有“证据/来由”锚点才算覆盖")
    return 0
