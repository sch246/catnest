"""独立验收：独立裁判通过后，才把交卷绑定到派发包。

这里只回答两件事：
1. 交上来的派发包/交卷，和窝里当前独立裁判要读的字节是否一致；
2. 上次登记通过之后，契约正文（含一跳依赖）有没有变。

“改参考、改 scope、改证据行”不属于契约正文，不会让通过记录失效。
正文锁由 intent_graph.bundle 提供；本模块不实现第二份。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from .intent_graph import bundle

RECEIPT_PREFIX = "<!-- witness-v1 "

STATE_LABELS = {
    "unverified": "待验收",
    "stale_contract": "契约已变",
    "stale_input": "验收失效",
    "broken": "无法核对",
}

_READ_ERRORS = (OSError, ValueError, KeyError, TypeError)


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# 旧内部调用名，保留兼容。
digest = fingerprint


def _short(value: str | None) -> str:
    return (value or "")[:12]


def _info(state: str, message: str, now: dict | None = None) -> dict:
    info = {"state": state, "message": message}
    if now is not None:
        info["now"] = now
    return info


def _rel(root: Path, path: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def _read_bytes(root: Path, path: Path, label: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ValueError(f"读不到{label}：{path}（{exc.strerror or exc}）") from exc


def current_state(root: Path, meta: dict) -> dict:
    """当前派发包、交卷、探针的指纹；锁直接取自 bundle 的正文锁。"""
    node = _node_id(meta.get("blind", ""))
    if not node:
        raise ValueError("独立裁判探针没有写 `# blind:`。")
    if node not in meta.get("atoms", []):
        raise ValueError(f"独立裁判探针必须把 {node} 写进 `# atoms:`。")
    text, locks = bundle(root, node)
    candidate = (root / meta.get("candidate", "")).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise ValueError(f"交卷路径必须在窝内：{meta.get('candidate')!r}")
    if not candidate.is_file():
        raise ValueError(f"窝里没有交卷文件：{meta.get('candidate')!r}")
    return {
        "node": node,
        "atoms": locks,
        "package": fingerprint(text.encode("utf-8")),
        "candidate": fingerprint(candidate.read_bytes()),
        "probe": fingerprint(meta["path"].read_bytes()),
    }


# 旧名保留，其他模块可能直接调用。
snapshot = current_state


def _node_id(value: str) -> str:
    return value.strip().strip("[]").strip()


def record_path(root: Path, meta: dict) -> Path:
    """旧验收记录路径；accept 的新记录用 accept_record_path。"""
    return root / "logs" / ("witness-" + meta["path"].stem + ".md")


def accept_record_path(root: Path, meta: dict) -> Path:
    return root / "logs" / ("accept-" + meta["path"].stem + ".md")


def _last_receipt(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        lines = path.read_text("utf-8").splitlines()
    except OSError:
        return {"_corrupt": "验收记录读不出来"}
    for line in reversed(lines):
        if line.startswith(RECEIPT_PREFIX):
            payload = line.removeprefix(RECEIPT_PREFIX).removesuffix(" -->").strip()
            try:
                value = json.loads(payload)
            except (TypeError, ValueError) as exc:
                return {"_corrupt": f"验收记录格式坏了（{exc}）"}
            return value if isinstance(value, dict) else {"_corrupt": "验收记录不是对象"}
    return None


def _latest_receipt(root: Path, meta: dict) -> tuple[Path | None, dict | None]:
    files = [p for p in (accept_record_path(root, meta), record_path(root, meta)) if p.is_file()]
    for path in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True):
        receipt = _last_receipt(path)
        if receipt is not None:
            return path, receipt
    return None, None


def _atom_changes(node: str, old_atoms: dict, now_atoms: dict) -> tuple[list[str], bool]:
    parts: list[str] = []
    contract = False
    for key in [node, *sorted(k for k in now_atoms if k != node)]:
        if key not in old_atoms:
            if key == node:
                parts.append(f"本节点 `[{node}]` 的正文锁不见了")
            else:
                parts.append(f"新增一跳依赖 `[{key}]`")
            contract = True
            continue
        if old_atoms[key] != now_atoms[key]:
            if key == node:
                parts.append(f"本节点 `[{node}]` 的契约正文改了")
            else:
                parts.append(f"一跳依赖 `[{key}]` 的契约正文改了")
            contract = True
    for key in old_atoms:
        if key not in now_atoms:
            if key == node:
                parts.append(f"本节点 `[{node}]` 的正文锁不见了")
            else:
                parts.append(f"去掉了一跳依赖 `[{key}]`")
            contract = True
    return parts, contract


def inspect(root: Path, meta: dict) -> dict:
    """返回 {state, message, now?}；state=pass 表示独立裁判该跑。"""
    node = _node_id(meta.get("blind", ""))
    try:
        now = current_state(root, meta)
    except _READ_ERRORS as exc:
        return _info("broken", f"还没法核对验收：{exc}")

    _record, receipt = _latest_receipt(root, meta)
    if receipt is None:
        return _info("unverified", f"`[{node}]` 还没验收：没有找到通过记录，请先让独立裁判跑一遍。", now)
    if "_corrupt" in receipt:
        return _info("broken", f"`[{node}]` 的验收记录坏了：{receipt['_corrupt']}；不把坏记录当通过。", now)
    if receipt.get("node") != node:
        return _info("broken", f"`[{node}]` 的验收记录对不上节点（记录里是 `{receipt.get('node')}`）。", now)

    old_atoms = receipt.get("atoms")
    if not isinstance(old_atoms, dict):
        return _info("broken", f"`[{node}]` 的验收记录缺少正文锁；不把坏记录当通过。", now)

    # 只认正文锁：换渲染器、依赖声明排序等让整包指纹变了，但 locks 没变，不算契约失效。
    parts, contract = _atom_changes(node, old_atoms, now["atoms"])
    if receipt.get("probe") != now["probe"]:
        parts.append("独立裁判探针改过了")
    if receipt.get("candidate") != now["candidate"]:
        parts.append("交卷文件在上次验收后被改过")
    if not parts:
        return _info("pass", "", now)

    detail = "；".join(parts)
    if contract:
        message = f"契约已变：{detail}。上次验收不再成立，请重新生成派发包并让独立裁判重跑。"
        return _info("stale_contract", message, now)
    message = f"验收已失效：{detail}。请重新交卷并验收。"
    return _info("stale_input", message, now)


def drift(root: Path, meta: dict) -> str | None:
    """兼容旧调用：只返回失效原因，通过时返回 None。"""
    info = inspect(root, meta)
    return None if info["state"] == "pass" else info["message"]


def _probe_metas(root: Path) -> list[dict]:
    from .check import parse_probe_meta

    probes_dir = root / "probes"
    if not probes_dir.is_dir():
        return []
    return [parse_probe_meta(path) for path in sorted(probes_dir.glob("probe_*.py"))]


def _find_blind_probe(root: Path, node: str) -> dict:
    matches = [meta for meta in _probe_metas(root) if _node_id(meta.get("blind", "")) == node]
    if not matches:
        raise ValueError(f"没有找到 `[{node}]` 的独立裁判；probes/ 里需要一个写着 `# blind: {node}` 的探针。")
    if len(matches) > 1:
        names = "、".join(m["path"].name for m in matches)
        raise ValueError(f"`[{node}]` 有 {len(matches)} 个独立裁判（{names}），无法确定用哪个。")
    return matches[0]


def _probe_state(root: Path, node: str) -> tuple[dict, dict]:
    meta = _find_blind_probe(root, node)
    return meta, current_state(root, meta)


def _write_accept_log(root: Path, meta: dict, repo: Path, state: dict, result: dict) -> Path:
    from . import state_dir

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path = state_dir(root) / f"accept-{state['node']}-{stamp}.log"
    body = [
        f"node: {state['node']}",
        f"repo: {repo}",
        f"probe: {meta['path']}",
        f"package: {state['package']}",
        f"candidate: {state['candidate']}",
        f"exit: {0 if result['ok'] else 1}",
        "--- 独立裁判输出 ---",
        result["output"],
    ]
    path.write_text("\n".join(body).rstrip() + "\n", encoding="utf-8")
    return path


def _append_receipt(path: Path, state: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.write(
            f"\n- 通过 `{state['node']}` · 派发包 `{_short(state['package'])}`"
            f" · 交卷 `{_short(state['candidate'])}`\n"
        )
        out.write(RECEIPT_PREFIX + json.dumps(state, sort_keys=True) + " -->\n")
    return path


def _package_mismatch(root: Path, meta: dict, node: str, given: str, now: dict) -> None:
    print(f"验收未登记：`[{node}]` 的派发包对不上。")
    _record, receipt = _latest_receipt(root, meta)
    if receipt and "_corrupt" not in receipt and given == receipt.get("package"):
        print("  原因：这是上次验收前的旧派发包，契约已经变了，旧包不能再用。")
    else:
        for other_meta in _probe_metas(root):
            other_node = _node_id(other_meta.get("blind", ""))
            if not other_node or other_node == node:
                continue
            try:
                text, _locks = bundle(root, other_node)
            except (OSError, ValueError, KeyError):
                continue
            if fingerprint(text.encode("utf-8")) == given:
                print(f"  原因：这份文件是 `[{other_node}]` 的派发包，节点拿错了。")
                break
        else:
            info = inspect(root, meta)
            if info["state"] in ("stale_contract", "stale_input", "broken"):
                detail = info["message"]
            else:
                detail = "包文件和当前契约对不上（可能拿错节点，或包被改动过）"
            print(f"  原因：{detail}")
    print(f"  当前派发包指纹：{_short(now['package'])}")
    print(f"  交来的包指纹：  {_short(given)}")
    print("  提示：重新生成派发包，再让写手按新包交卷；之前的通过记录不会替这份包盖章。")


def _run_accept(root: Path, meta: dict, repo_arg: str, state: dict, record: Path) -> int:
    from .check import run_probe

    node = state["node"]
    repo = Path(repo_arg).expanduser().resolve()
    result = run_probe(root, repo, meta)
    log_path = _write_accept_log(root, meta, repo, state, result)
    try:
        after = current_state(root, meta)
    except _READ_ERRORS as exc:
        print(f"验收未登记：`[{node}]` 在裁判运行期间读不到输入了（{exc}）。")
        print(f"  日志：{_rel(root, log_path)}")
        return 2
    if not result["ok"]:
        print(f"验收未通过：`[{node}]` 的独立裁判没有通过（退出码非 0）。")
        print(f"  裁判摘录：{result['output'].splitlines()[0] if result['output'] else '没有输出'}")
        print(f"  完整日志：{_rel(root, log_path)}")
        print("  摘要：没有写入验收记录；先按裁判意见修交卷，再重新验收。")
        return 1
    if after != state:
        print(f"验收未登记：`[{node}]` 在裁判运行期间，派发包、交卷或探针又变了。")
        print("  这次通过不算数；等输入稳定后重新验收。")
        print(f"  日志：{_rel(root, log_path)}")
        return 2
    _append_receipt(record, state)
    print(f"验收通过 [{node}]：题目和交卷均已核对，独立裁判通过。记录：{_rel(root, record)}")
    return 0


def cmd_accept(root: Path, args) -> int:
    node = _node_id(args.node)
    try:
        meta, state = _probe_state(root, node)
        package_bytes = _read_bytes(root, Path(args.package_file).expanduser(), "派发包文件")
        implementation_bytes = _read_bytes(
            root, Path(args.implementation_file).expanduser(), "交卷文件"
        )
    except _READ_ERRORS as exc:
        print(f"验收未登记：`[{node}]` 的验收材料读不了。")
        print(f"  原因：{exc}")
        print("  摘要：没有写入验收记录。")
        return 2

    given_package = fingerprint(package_bytes)
    if given_package != state["package"]:
        _package_mismatch(root, meta, node, given_package, state)
        return 2

    given_implementation = fingerprint(implementation_bytes)
    if given_implementation != state["candidate"]:
        candidate = meta.get("candidate", "")
        print(f"验收未登记：`[{node}]` 交来的实现文件和独立裁判要读的交卷不是同一份。")
        print(f"  裁判读的是：`{candidate}`（指纹 {_short(state['candidate'])}）")
        print(f"  你交的是：  `{args.implementation_file}`（指纹 {_short(given_implementation)}）")
        print("  提示：把同一份交卷放到裁判要读的位置，或确认 --implementation-file 指对了文件。")
        print("  摘要：没有写入验收记录。")
        return 2

    return _run_accept(root, meta, args.repo, state, accept_record_path(root, meta))


def cmd_witness(root: Path, args) -> int:
    """旧验收入口：已隐藏，保留给旧脚本；按 sha 直接核对。"""
    node = _node_id(args.node)
    try:
        meta, state = _probe_state(root, node)
    except _READ_ERRORS as exc:
        print(f"旧验收入口未登记：{exc}")
        return 2
    if state["package"] != args.package_sha or state["candidate"] != args.candidate_sha:
        print("旧验收入口未登记：派发包或交卷的 sha 和当前值不一致。")
        print(f"  当前派发包：{state['package']}")
        print(f"  当前交卷：  {state['candidate']}")
        return 2
    return _run_accept(root, meta, args.repo, state, record_path(root, meta))
