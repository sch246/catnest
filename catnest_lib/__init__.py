"""Shared atom parsing, single-source role policy, and ACT-R touch state for catnest."""

from __future__ import annotations

import json
import math
import os
import re
import time
from pathlib import Path

ATOM_RE = re.compile(r"^###\s+\[([A-Za-z0-9_-]+)\]\s+(.+)$", re.M)
NATURE_RE = re.compile(r"^\s*-\s*\*\*性质\*\*[：:]\s*`?\[(河岸|裁决|事实|意图)\]`?", re.M)
ALIAS_RE = re.compile(r"^\s*-\s*\*\*别名\*\*[：:]\s*(.+)$", re.M)
ANCHOR_RE = re.compile(r"^\s*-\s*\*\*锚点\*\*[：:]\s*(.+)$", re.M)
EVIDENCE_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*证据\*\*|证据)\s*[：:]\s*(.+)$", re.M)
ORIGIN_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*来由\*\*|来由)\s*[：:]\s*(.+)$", re.M)
COLLISION_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*碰撞\*\*|碰撞)\s*[：:]\s*(.+)$", re.M)
DEATH_RE = re.compile(r"^\s*-\s*\*\*死亡条件\*\*[：:]\s*(.+)$", re.M)
MATERIALIZED_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*物化\*\*|物化)\s*[：:]\s*(.+)$", re.M)
ASSERTION_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*断言\*\*|断言)\s*[：:]\s*(.+)$", re.M)
PARENT_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*上级\*\*|上级)\s*[：:]\s*(.+)$", re.M)
DEPENDENCY_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*依赖\*\*|依赖)\s*[：:]\s*(.+)$", re.M)
SCOPE_RE = re.compile(r"^\s*(?:-\s*)?(?:\*\*scope\*\*|scope|作用域)\s*[：:]\s*(.+)$", re.M | re.I)
JAVA_ANCHOR_RE = re.compile(r"`([^`\s]+?\.java)#L(\d+)(?:-L?(\d+))?`")
PLACEHOLDER_VAL_RE = re.compile(r"^(?:无|暂无|待补|待定|none|n/a|tbd|-+)$", re.I)
PAGE_ID_RE = re.compile(r"<!--\s*id:\s*([A-Za-z0-9_-]+)\s*-->")
H2_RE = re.compile(r"^##\s+")
REF_SECTION_RE = re.compile(r"^##\s+参考\s*$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


def normalize_repo_path(path: str) -> str:
    """Normalize a repo-root-relative path for intent-graph matching."""
    p = path.strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def split_atom_ids(raw: str) -> list[str]:
    out: list[str] = []
    for tok in re.split(r"[,，、;；\s]+", raw):
        tok = tok.strip().strip("`'\"")
        if tok and not PLACEHOLDER_VAL_RE.match(tok) and tok not in out:
            out.append(tok)
    return out


def split_scope_patterns(raw: str) -> list[str]:
    """Read one-or-more repo-root-relative globs; backticks are authoritative."""
    ticks = re.findall(r"`([^`]+)`", raw)
    chunks = ticks if ticks else [raw]
    out: list[str] = []
    for chunk in chunks:
        for tok in re.split(r"[,，;；\s]+", chunk.strip()):
            tok = tok.strip().strip("`'\"")
            if tok and not PLACEHOLDER_VAL_RE.match(tok) and tok not in out:
                out.append(tok)
    return out


def extract_java_anchors(*texts: str) -> list[dict]:
    """Extract exact backticked `path/Foo.java#Lx-Ly` anchors from evidence/origin text."""
    out: list[dict] = []
    seen: set[tuple[str, int, int]] = set()
    for text in texts:
        if not text:
            continue
        for m in JAVA_ANCHOR_RE.finditer(text):
            path = normalize_repo_path(m.group(1))
            start = int(m.group(2))
            end = int(m.group(3)) if m.group(3) else start
            key = (path, start, end)
            if key in seen:
                continue
            seen.add(key)
            out.append({"path": path, "start": start, "end": end})
    return out


def extract_materialized_paths(mat_text: str) -> list[str]:
    ticks = re.findall(r"`([^`]+)`", mat_text)
    tokens = ticks if ticks else re.split(r"[,，;；\s]+", mat_text)
    out: list[str] = []
    for tok in tokens:
        p = tok.split("#", 1)[0].strip().strip("`'\"")
        if p and p not in (".", "./", "/") and not PLACEHOLDER_VAL_RE.match(p):
            out.append(p)
    return out
UNCLOSED_RE = re.compile(r"(?:\[未闭合\]|\[UNCLOSED\]|(?:^|\n|\*\*)\s*张力\s*(?:\*\*)?\s*[：:])", re.I)
USES_KEEP = 40


def engine_root() -> Path:
    return Path(os.environ.get("CATNEST_HOME") or Path(__file__).resolve().parent.parent).expanduser().resolve()


def is_unclosed_tension(text: str, title: str = "") -> bool:
    combined = f"{title}\n{text}" if title else text
    return bool(UNCLOSED_RE.search(combined))


def load_roles_config(root: Path | None = None) -> dict:
    base_file = engine_root() / "roles.json"
    cfg: dict = json.loads(base_file.read_text("utf-8")) if base_file.is_file() else {"defaults": {}, "roles": {}}
    if root is not None:
        custom = root.resolve() / "roles.json"
        if custom.is_file() and custom != base_file.resolve():
            try:
                ov = json.loads(custom.read_text("utf-8"))
                cfg.setdefault("defaults", {}).update(ov.get("defaults") or {})
                for rname, rspec in (ov.get("roles") or {}).items():
                    if rname in cfg.setdefault("roles", {}):
                        cfg["roles"][rname] = {**cfg["roles"][rname], **rspec}
                    else:
                        cfg["roles"][rname] = rspec
            except (OSError, ValueError):
                pass
    return cfg


def render_role_card_from_config(role: str, cfg: dict) -> str:
    rspec = (cfg.get("roles") or {}).get(role)
    if not rspec:
        return ""
    lines = []
    for b in rspec.get("bullets") or []:
        lines.append(f"- {b.format_map(rspec)}")
    return "\n".join(lines)


def render_roles_markdown(cfg: dict) -> str:
    lines = ["# catnest 角色行动契约卡（由 `roles.json` 单一真源生成，随 `assemble --role` 注入）", ""]
    for role in ("main", "deputy", "worker", "tentacle"):
        if role not in (cfg.get("roles") or {}):
            continue
        lines.append(f"## {role}")
        lines.append(render_role_card_from_config(role, cfg))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def state_dir(root: Path) -> Path:
    d = root / "_state"
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_uses(root: Path) -> dict[str, list[int]]:
    p = state_dir(root) / "uses.json"
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def touch_key(root: Path, key: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    uses = load_uses(root)
    times = uses.setdefault(key, [])
    if times and now - times[-1] < 60:
        return
    times.append(round(now))
    del times[:-USES_KEEP]
    (state_dir(root) / "uses.json").write_text(
        json.dumps(uses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def actr_score(uses: dict[str, list[int]], key: str, mtime: float, now: float | None = None) -> float:
    now = time.time() if now is None else now
    clock = now - now % 3600  # Hourly bucket preserves prompt prefix stability
    times = [t for t in uses.get(key, []) if t < clock] + [min(mtime, clock - 60)]
    return math.log(sum(max(clock - t, 60.0) ** -0.5 for t in times))


def _outside_fence(lines: list[str]) -> list[bool]:
    """True for lines that are not inside a fenced code block."""
    outside: list[bool] = []
    fence: str | None = None
    for line in lines:
        outside.append(fence is None)
        m = FENCE_RE.match(line)
        if not m:
            continue
        mark = m.group(1)[0]
        if fence is None:
            fence = mark
        elif fence == mark:
            fence = None
    return outside


def _has_legacy_atoms(lines: list[str], outside: list[bool]) -> bool:
    return any(outside[i] and ATOM_RE.match(line) for i, line in enumerate(lines))


def _page_sections(text: str) -> dict | None:
    """Split a single-node page into title/ID/contract.

    The contract ends at the first level-2 heading that is not inside a fenced
    code block, so contracts may freely contain code. Returns None when the
    file carries no `<!-- id: ... -->` marker (an old non-atom document).
    """
    lines = text.splitlines()
    outside = _outside_fence(lines)
    title_i = next(
        (i for i, line in enumerate(lines) if outside[i] and line.startswith("# ")),
        None,
    )
    markers: list[tuple[int, str]] = []
    for i, line in enumerate(lines):
        if outside[i]:
            markers.extend((i, m.group(1)) for m in PAGE_ID_RE.finditer(line))
    if not markers:
        return None
    if title_i is None:
        raise ValueError("page has `<!-- id: ... -->` but no `# title`")
    if len(markers) > 1:
        raise ValueError(
            f"one node per page: found {len(markers)} `<!-- id: ... -->` markers"
        )
    marker_i, node_id = markers[0]
    if marker_i < title_i:
        raise ValueError("`<!-- id: ... -->` must appear after the `# title` line")
    h2 = [
        i
        for i in range(title_i + 1, len(lines))
        if outside[i] and H2_RE.match(lines[i])
    ]
    if h2 and marker_i > h2[0]:
        raise ValueError("`<!-- id: ... -->` must appear before the first `##` section")
    if any(line.strip() for line in lines[title_i + 1 : marker_i]):
        raise ValueError("`<!-- id: ... -->` must directly follow the `# title` line")
    contract_end = h2[0] if h2 else len(lines)
    start, end = marker_i + 1, contract_end
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    title = lines[title_i][2:].strip()
    if not title:
        raise ValueError("page title after `#` is empty")
    return {
        "id": node_id,
        "title": title,
        "contract": "\n".join(lines[start:end]),
        "lines": lines,
        "outside": outside,
    }


def _reference_text(lines: list[str], outside: list[bool]) -> str:
    """Metadata lives under `## 参考`; `## 分工` stays internal navigation."""
    for i, line in enumerate(lines):
        if outside[i] and REF_SECTION_RE.match(line.rstrip()):
            end = next(
                (
                    j
                    for j in range(i + 1, len(lines))
                    if outside[j] and H2_RE.match(lines[j])
                ),
                len(lines),
            )
            return "\n".join(lines[i:end])
    return ""


def _atom_fields(meta: str) -> dict:
    """Parse the legacy metadata vocabulary from one region."""
    am = ALIAS_RE.search(meta)
    nm = NATURE_RE.search(meta)
    anc = ANCHOR_RE.search(meta)
    ev = EVIDENCE_RE.search(meta)
    orig = ORIGIN_RE.search(meta)
    col = COLLISION_RE.search(meta)
    dm = DEATH_RE.search(meta)
    mat = MATERIALIZED_RE.search(meta)
    asrt = ASSERTION_RE.search(meta)
    pm = PARENT_RE.search(meta)
    dpm = DEPENDENCY_RE.search(meta)
    scm = SCOPE_RE.search(meta)
    return {
        "aliases": [a.strip() for a in re.split(r"[,，、;；]", am.group(1)) if a.strip()] if am else [],
        "nature": nm.group(1) if nm else None,
        "anchor_text": anc.group(1).strip() if anc else "",
        "has_anchor": bool(anc),
        "evidence_text": ev.group(1).strip() if ev else "",
        "has_evidence": bool(ev),
        "origin_text": orig.group(1).strip() if orig else "",
        "has_origin": bool(orig),
        "collision_text": col.group(1).strip() if col else "",
        "has_collision": bool(col),
        "death_text": dm.group(1).strip() if dm else "",
        "has_death": bool(dm),
        "materialized_text": mat.group(1).strip() if mat else "",
        "has_materialized": bool(mat),
        "assertion_text": asrt.group(1).strip() if asrt else "",
        "has_assertion": bool(asrt),
        "declared_parents": split_atom_ids(pm.group(1)) if pm else [],
        "dependencies": split_atom_ids(dpm.group(1)) if dpm else [],
        "scopes": split_scope_patterns(scm.group(1)) if scm else [],
        "mapped": extract_java_anchors(
            ev.group(1) if ev else "",
            orig.group(1) if orig else "",
        ),
    }


def _parse_legacy_file(root: Path, f: Path, text: str) -> list[dict]:
    out: list[dict] = []
    matches = list(ATOM_RE.finditer(text))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.start() : end].strip()
        fields = _atom_fields(body)
        parents = fields.pop("declared_parents")
        out.append({
            "kind": "canon",
            "format": "legacy",
            "id": m.group(1),
            "title": m.group(2).strip(),
            "path": str(f.relative_to(root)),
            "body": body,
            "contract": None,
            "parent": parents[0] if parents else None,
            "parents": parents,
            "mtime": f.stat().st_mtime,
            **fields,
        })
    return out


def _parse_canon_page(root: Path, f: Path, text: str) -> list[dict]:
    lines = text.splitlines()
    outside = _outside_fence(lines)
    sec = _page_sections(text)
    if sec is None:
        has_reference = any(
            outside[i] and REF_SECTION_RE.match(line.rstrip())
            for i, line in enumerate(lines)
        )
        if f.name == "INDEX.md" or has_reference:
            raise ValueError(
                f"{f.relative_to(root)}: missing `<!-- id: ... -->` marker"
            )
        return []
    if not sec["contract"]:
        raise ValueError(f"{f.relative_to(root)}: contract body is empty")
    fields = _atom_fields(_reference_text(sec["lines"], sec["outside"]))
    parents = fields.pop("declared_parents")
    return [{
        "kind": "canon",
        "format": "page",
        "id": sec["id"],
        "title": sec["title"],
        "path": str(f.relative_to(root)),
        "body": text,
        "contract": sec["contract"],
        "parent": None,
        "parents": [],
        "declared_parents": parents,
        "mtime": f.stat().st_mtime,
        **fields,
    }]


def parse_canon_atoms(root: Path) -> list[dict]:
    """Parse every canon node, old `### [ID]` atoms or new single-node pages.

    New pages derive their parent from the canon directory path, so any
    `- **上级**` they declare is kept as `declared_parents` but never applied.
    Legacy atoms keep their explicit 上级 and are otherwise unchanged.
    """
    out: list[dict] = []
    cdir = root / "canon"
    if not cdir.is_dir():
        return out
    for f in sorted(cdir.rglob("*.md")):
        if f.name.lower() == "readme.md":
            continue
        text = f.read_text("utf-8")
        lines = text.splitlines()
        if _has_legacy_atoms(lines, _outside_fence(lines)):
            out.extend(_parse_legacy_file(root, f, text))
        else:
            out.extend(_parse_canon_page(root, f, text))
    return out


def parse_doc_items(root: Path, folder: str) -> list[dict]:
    out: list[dict] = []
    d = root / folder
    if not d.is_dir():
        return out
    for f in sorted(d.rglob("*.md") if folder == "open" else d.glob("*.md")):
        text = f.read_text("utf-8")
        title = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("#")), f.stem)
        am = ALIAS_RE.search(text)
        aliases = [a.strip() for a in re.split(r"[,，、;；]", am.group(1)) if a.strip()] if am else []
        links = []
        if folder == "open":
            lines = text.splitlines()
            for line, outside in zip(lines, _outside_fence(lines)):
                match = re.fullmatch(r"(?:-\s*)?(?:关联|\*\*关联\*\*)\s*[：:]\s*(.+)", line.strip()) if outside else None
                if match:
                    links.extend(i for i in split_atom_ids(match[1]) if i not in links)
        out.append({
            "related": links,
            "kind": folder,
            "id": f.relative_to(root).with_suffix("").as_posix(),
            "title": title,
            "path": str(f.relative_to(root)),
            "body": text,
            "aliases": aliases,
            "mtime": f.stat().st_mtime,
        })
    return out
