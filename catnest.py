#!/usr/bin/env python3
"""catnest: zero-dependency self-maintaining workflow CLI (猫窝)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from catnest_lib import parse_canon_atoms
from catnest_lib.assemble import cmd_assemble
from catnest_lib.check import cmd_check
from catnest_lib.maintenance import cmd_friction, cmd_note, cmd_settle
from catnest_lib.recall import cmd_recall, cmd_touch

DIRS = ("canon", "probes", "open", "logs", "_state")


def find_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    cur = Path.cwd().resolve()
    for p in (cur, *cur.parents):
        if (p / "boot.md").is_file() and (p / "canon").is_dir():
            return p
    return cur


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.target).expanduser().resolve()
    for d in DIRS:
        (root / d).mkdir(parents=True, exist_ok=True)
    gi = root / ".gitignore"
    if not gi.exists():
        gi.write_text("_state/\n__pycache__/\n*.pyc\n", encoding="utf-8")
    boot = root / "boot.md"
    if not boot.exists() or args.force:
        name = args.name or root.name
        boot.write_text(
            f"# {name} · 猫窝潜意识路由表（boot.md）\n\n"
            "> 猫是有名字的组装配方，不是割据实体；所有猫共享同一个窝（`canon/` + `open/` + `logs/`）。\n\n"
            "## 环境与仓库映射\n"
            f"- **猫窝根**：`{root}`\n\n"
            "## 猫配方（`catnest assemble <猫名>`）\n"
            "- `orange`（橘猫 · 全局前台与碰撞裁决）：`canon/*.md`, `open/*.md`\n\n"
            "## 当前活接力棒（滚动覆写，≤5 行）\n"
            "- **初始化**：等待写入首批 `[河岸]`/`[裁决]`/`[事实]` 原子与 `probes/` 猫须探针。\n",
            encoding="utf-8",
        )
    print(f"initialized catnest: {root}")
    return 0


def cmd_status(root: Path, _args: argparse.Namespace) -> int:
    canon_files = sorted((root / "canon").rglob("*.md")) if (root / "canon").is_dir() else []
    atoms = parse_canon_atoms(root)
    probes = sorted((root / "probes").glob("probe_*.py")) if (root / "probes").is_dir() else []
    opens = sorted((root / "open").glob("*.md")) if (root / "open").is_dir() else []
    logs = sorted((root / "logs").glob("*.md")) if (root / "logs").is_dir() else []
    suspect = root / "_state" / "suspect.md"
    if not suspect.is_file():
        check_state = "还没检查（运行 catnest check）"
    else:
        first = (suspect.read_text("utf-8").splitlines() or [""])[0]
        check_state = "干净" if "CLEAN" in first else ("有告警" if "ALERT" in first else "已生成")
    print(f"窝：      {root}")
    print(f"契约页：  {len(canon_files)} 页，{len(atoms)} 个节点")
    print(f"探针：    {len(probes)} 个")
    print(f"待办：    {len(opens)} 条")
    print(f"日志：    {len(logs)} 个文件")
    print(f"上次检查：{check_state}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="catnest", description="猫窝：自维护的人机研发工作流命令行")
    p.add_argument("--root", help="猫窝根目录（默认从当前目录向上自动找）")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="初始化一个猫窝目录")
    s.add_argument("target", nargs="?", default=".")
    s.add_argument("--name")
    s.add_argument("--force", action="store_true")
    s.set_defaults(handler=lambda _r, a: cmd_init(a))

    s = sub.add_parser("status", help="看猫窝本体状态")
    s.set_defaults(handler=cmd_status)

    s = sub.add_parser("recall", help="按关键词找回契约、证据与历史")
    s.add_argument("query")
    s.add_argument("--top", type=int, default=6)
    s.add_argument("--no-logs", action="store_true")
    s.add_argument("--json", action="store_true", help="用 JSON 输出")
    s.set_defaults(handler=cmd_recall)

    s = sub.add_parser("touch", help="记一次引用，参与后续的遗忘排序")
    s.add_argument("key")
    s.set_defaults(handler=cmd_touch)

    s = sub.add_parser("assemble", help="装配上下文：按 boot.md 配方输出整包，或 --node 导出盲写局部包")
    s.add_argument("recipe", nargs="?")
    s.add_argument("--role", default="main", choices=("main", "deputy", "worker", "tentacle", "none"), help="前置的角色行动卡")
    s.add_argument("--task", help="带着任务去查已有契约、未闭合项和外部证据的碰撞")
    s.add_argument("--list", action="store_true", help="只列出配方，不输出上下文")
    s.add_argument("--files-only", action="store_true", help="只列出解析到的文件路径，不打印内容")
    s.add_argument("--print", dest="print_bundle", action="store_true", help="超出启动预算也强制输出整包")
    s.add_argument("--max-lines", type=int, default=200, help="启动上下文行预算（默认 200）")
    s.add_argument("--max-bytes", type=int, default=25_000, help="启动上下文 UTF-8 字节预算（默认 25000）")
    s.add_argument("--no-touch", action="store_true", help="不记录本次引用")
    s.add_argument("--json", action="store_true", help="用 JSON 输出")
    s.add_argument("--node", metavar="ID", help="只导出这个原子和它的一跳依赖（盲写局部包）")
    s.set_defaults(handler=cmd_assemble)

    from catnest_lib.intent_graph import cmd_tree, cmd_impact, cmd_review, cmd_coverage
    from catnest_lib.forge import cmd_forge
    from catnest_lib.witness import cmd_accept
    s = sub.add_parser(
        'accept',
        help='验收交卷：独立裁判通过后才登记，防止拿错包',
        description='验收交卷：按文件字节核对派发包和交卷，独立裁判通过后才登记。',
    )
    s.add_argument('--node', required=True, metavar='ID', help='要验收的原子 ID')
    s.add_argument('--repo', required=True, help='独立裁判对照的代码仓库路径')
    s.add_argument('--package-file', required=True, metavar='FILE',
                  help='派发时交给写手的局部包文件；按文件字节核对，不是取当前值')
    s.add_argument('--implementation-file', required=True, metavar='FILE',
                  help='写手交回的实现文件；必须是独立裁判要读的同一份')
    s.set_defaults(handler=cmd_accept)

    s = sub.add_parser('tree', help='查看这一枝挂在谁下面（上级树）')
    s.add_argument('node', nargs='?')
    s.set_defaults(handler=cmd_tree)
    s = sub.add_parser('impact', help='查反向依赖：改这里会牵动谁')
    s.add_argument('target')
    s.set_defaults(handler=cmd_impact)
    s = sub.add_parser('review', help='查看意图差异卡；给定节点时只看挂在它上面的卡')
    s.add_argument('node', nargs='?')
    s.set_defaults(handler=cmd_review)
    s = sub.add_parser('coverage', help='拿 Git 提交做覆盖统计（分母来自提交，不靠手填清单）')
    s.add_argument('--repo', required=True)
    s.add_argument('--ref', default='HEAD')
    s.set_defaults(handler=cmd_coverage)

    s = sub.add_parser('forge', help='交叉火炼抽样与 MDL 描述长度账（删除测试 + 跨分支坍缩）')
    s.add_argument('--k', type=int, default=3, help='随机跨分支抽取的节点数（默认 3）')
    s.add_argument('--seed', type=int, help='抽样随机种子（可选，便于复现）')
    s.add_argument('--nodes', help='手动指定炉内节点 ID（逗号分隔），用于定向火炼或复算 ΔL')
    s.add_argument('--include-index', action='store_true', help='随机抽样时包含目录页 INDEX.md')
    s.add_argument('--stats', action='store_true', help='仅输出全窝净描述长度账 L(Model) 与肥瘦榜')
    s.add_argument('--json', action='store_true', help='用 JSON 输出')
    s.set_defaults(handler=cmd_forge)

    s = sub.add_parser("check", help="跑行为探针并刷新告警文件（_state/suspect.md）")
    s.add_argument("--all", action="store_true", help="不看 diff，跑全部探针")
    s.add_argument("--mutate", action="store_true", help="变异自检：契约被破坏时探针必须变红")
    s.add_argument("--diff", help="Git 变更范围，例如 HEAD~1..HEAD")
    s.add_argument("--repo", help="对照的代码仓库路径")
    s.add_argument("--install-hook", help="在目标仓库装提交后自动检查的钩子（不阻塞提交）")
    s.set_defaults(handler=cmd_check)

    s = sub.add_parser("note", aliases=["inbox"], help="把想法或约束丢进收件箱，并立刻查已有契约的碰撞")
    s.add_argument("text")
    s.add_argument("--context", help="可选的上下文位置")
    s.add_argument("--open", action="store_true", help="同时提升为 open/ 里的待办卡")
    s.add_argument("--top", type=int, default=5, help="显示几条碰撞结果（0 为跳过）")
    s.set_defaults(handler=cmd_note)

    s = sub.add_parser("friction", help="把运行时的摩擦记回日志（可选提升为待办）")
    s.add_argument("summary")
    s.add_argument("--kind", default="other", choices=("miss", "false-alarm", "bloat", "drift", "other"), help="摩擦类型")
    s.add_argument("--atom", help="相关的契约节点 ID")
    s.add_argument("--context", help="Short context or pointer")
    s.add_argument("--open", action="store_true", help="Also promote into open/ for active resolution")
    s.add_argument("--meta", action="store_true", help="把工作流本身的摩擦记回 catnest 项目")
    s.set_defaults(handler=cmd_friction)

    s = sub.add_parser("settle", aliases=["purr"], help="沉降过期待办（保留未闭合项），并抽样回看契约")
    s.add_argument("--days", type=int, default=14, help="超过多少天算过期（默认 14）")
    s.add_argument("--sample", type=int, default=2, help="抽样回看几个契约（默认 2）")
    s.add_argument("--seed", type=int, help="抽样随机种子")
    s.add_argument("--repo", help="取 Git 回退信号的代码仓库")
    s.add_argument("--transcript", help="可选的会话记录路径，用来写隐私安全的步骤指针")
    s.add_argument("--apply", action="store_true", help="真的把过期且已解决的待办移进 logs/")
    s.set_defaults(handler=cmd_settle)
    return p


def build_legacy_witness_parser() -> argparse.ArgumentParser:
    """旧验收入口：不进主 help，仍接受原来的参数。"""
    p = argparse.ArgumentParser(prog="catnest witness", description="旧验收入口（兼容旧脚本，建议改用 accept）")
    p.add_argument("--root")
    p.add_argument("--node", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--package-sha", required=True)
    p.add_argument("--candidate-sha", required=True)
    return p


def _split_legacy_witness(argv: list[str]) -> tuple[list[str], list[str]] | None:
    """把 `[--root X] witness ...` 从主命令里摘出来，让主 help 不出现 witness。"""
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "witness":
            return argv[:i], argv[i + 1:]
        if tok == "--root":
            i += 2
        elif tok.startswith("--root="):
            i += 1
        else:
            return None
    return None


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    legacy = _split_legacy_witness(raw)
    if legacy is not None:
        prefix, rest = legacy
        args = build_legacy_witness_parser().parse_args(prefix + rest)
        from catnest_lib.witness import cmd_witness
        return cmd_witness(find_root(args.root), args)
    args = build_parser().parse_args(raw)
    try:
        return args.handler(find_root(args.root), args)
    except (ValueError, OSError) as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
