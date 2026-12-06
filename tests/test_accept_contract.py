"""独立临时窝的 CLI 集成测试：accept 必须独立裁判通过才登记，且不误盖章。

只从命令行观察行为，不导入 catnest_lib，避免用实现自证实现。
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "catnest.py"

INDEX_PAGE = """# DEMO 演示入口
<!-- id: DEMO -->

这一窝只用来验证验收流程。
"""

LABEL_PAGE = """# LABEL 借期标签
<!-- id: LABEL -->

书架标签显示当前借期。

## 参考

- **依赖**：ORDER
- **证据**：`src/main/java/demo/Label.java#L10-L20`
- **scope**：`src/main/java/demo/**`
"""

ORDER_PAGE = """# ORDER 借期从哪来
<!-- id: ORDER -->

借期优先参考分类。

## 参考

- **证据**：`src/main/java/demo/Order.java#L1-L8`
- **scope**：`src/main/java/demo/**`
"""



PROBE = """#!/usr/bin/env python3
# blind: LABEL
# atoms: LABEL
# candidate: artifacts/answer.py
# kind: ANCHORED
# summary: 演示独立裁判：交卷必须给出约定值
# watches: artifacts/answer.py, probes/probe_label.py

import argparse
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', required=True)
    ap.add_argument('--repo', default='.')
    args = ap.parse_args()
    candidate = Path(args.root) / 'artifacts' / 'answer.py'
    text = candidate.read_text('utf-8') if candidate.is_file() else ''
    if 'RETURN = 7' not in text:
        print('独立裁判：交卷没有给出约定值 RETURN = 7')
        return 1
    print('独立裁判：交卷与约定一致')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
"""


class AcceptContractTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.nest = self.tmp / "nest"
        for rel in ("canon", "probes", "artifacts", "logs", "open", "_state"):
            (self.nest / rel).mkdir(parents=True)
        self.write("canon/INDEX.md", INDEX_PAGE)
        self.write("canon/LABEL.md", LABEL_PAGE)
        self.write("canon/ORDER.md", ORDER_PAGE)
        self.write("probes/probe_label.py", PROBE)
        self.write("artifacts/answer.py", "RETURN = 7\n")
        self._package_seq = 0

    # -- helpers -------------------------------------------------------
    def write(self, rel: str, text: str) -> Path:
        path = self.nest / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def edit(self, rel: str, old: str, new: str) -> None:
        path = self.nest / rel
        text = path.read_text("utf-8")
        self.assertIn(old, text, f"{rel} 里找不到要改的文本")
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CLI), "--root", str(self.nest), *args],
            capture_output=True, text=True, cwd=ROOT, check=False,
        )

    def package(self, node: str = "LABEL") -> Path:
        proc = self.cli("assemble", "--node", node)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self._package_seq += 1
        path = self.tmp / f"package-{node}-{self._package_seq}.txt"
        path.write_text(proc.stdout, encoding="utf-8")
        return path

    def accept(self, package: Path, implementation: Path | str | None = None) -> subprocess.CompletedProcess:
        impl = implementation or (self.nest / "artifacts" / "answer.py")
        return self.cli(
            "accept", "--node", "LABEL", "--repo", str(self.nest),
            "--package-file", str(package), "--implementation-file", str(impl),
        )

    def check(self) -> subprocess.CompletedProcess:
        return self.cli("check", "--all")

    def receipt_count(self) -> int:
        total = 0
        for path in (self.nest / "logs").glob("*.md"):
            total += path.read_text("utf-8").count("<!-- witness-v1 ")
        return total

    def accept_initial(self) -> None:
        proc = self.accept(self.package())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(self.receipt_count(), 1)
        self.assertIn("验收通过", proc.stdout)
        self.assertIn("题目和交卷均已核对", proc.stdout)
        self.assertNotIn("witness", proc.stdout.lower())

    # -- cases ---------------------------------------------------------
    def test_check_before_accept_says_pending(self) -> None:
        proc = self.check()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("待验收", proc.stdout)
        self.assertIn("检查需处理", proc.stdout)
        self.assertIn("0/1 项通过", proc.stdout, "没验收的探针不能算通过")
        self.assertNotIn("1/1 项通过", proc.stdout)

    def test_failed_judge_is_not_recorded(self) -> None:
        self.write("artifacts/answer.py", "RETURN = 8\n")
        proc = self.accept(self.package())
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("验收未通过", proc.stdout)
        self.assertIn("没有写入验收记录", proc.stdout)
        self.assertEqual(self.receipt_count(), 0, "裁判没过不该留回执")

    def test_reference_and_scope_edits_keep_acceptance(self) -> None:
        self.accept_initial()
        before = self.package().read_bytes()

        self.edit("canon/LABEL.md", "Label.java#L10-L20", "Label.java#L10-L30")
        self.edit("canon/LABEL.md", "`src/main/java/demo/**`", "`src/main/java/demo/*.java`")
        self.edit("canon/ORDER.md", "Order.java#L1-L8", "Order.java#L1-L12")

        self.assertEqual(self.package().read_bytes(), before, "参考区不该进入派发包")
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("契约已变：", proc.stdout)
        self.assertNotIn("待验收 [", proc.stdout)
        self.assertNotIn("盲写待处理", proc.stdout)
        self.assertEqual(self.receipt_count(), 1)

    def test_self_contract_change_names_node(self) -> None:
        self.accept_initial()
        self.edit(
            "canon/LABEL.md",
            "书架标签显示当前借期。",
            "书架标签显示当前借期和到期日期。",
        )
        proc = self.check()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("契约已变", proc.stdout)
        self.assertIn("本节点 `[LABEL]` 的契约正文改了", proc.stdout)

    def test_one_hop_dependency_change_is_named(self) -> None:
        self.accept_initial()
        self.edit(
            "canon/ORDER.md",
            "借期优先参考分类。",
            "借期优先参考分类；未分类时取七天。",
        )
        proc = self.check()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("契约已变", proc.stdout)
        self.assertIn("一跳依赖 `[ORDER]`", proc.stdout)
        self.assertNotIn("本节点 `[LABEL]`", proc.stdout)

    def test_old_package_and_wrong_implementation_are_not_stamped(self) -> None:
        self.accept_initial()
        old_package = self.package()
        self.edit(
            "canon/ORDER.md",
            "借期优先参考分类。",
            "借期优先参考分类；未分类时取七天。",
        )
        new_package = self.package()
        self.assertNotEqual(old_package.read_bytes(), new_package.read_bytes())
        before = self.receipt_count()

        stale = self.accept(old_package)
        self.assertEqual(stale.returncode, 2, stale.stdout + stale.stderr)
        self.assertIn("旧派发包", stale.stdout)
        self.assertEqual(self.receipt_count(), before, "旧包不该被盖章")

        wrong = self.write("artifacts/other-answer.py", "RETURN = 9\n")
        mismatch = self.accept(new_package, wrong)
        self.assertEqual(mismatch.returncode, 2, mismatch.stdout + mismatch.stderr)
        self.assertIn("不是同一份", mismatch.stdout)
        self.assertEqual(self.receipt_count(), before, "错交卷不该被盖章")

        fresh = self.accept(new_package)
        self.assertEqual(fresh.returncode, 0, fresh.stdout + fresh.stderr)
        self.assertEqual(self.receipt_count(), before + 1)
        self.assertEqual(self.check().returncode, 0)


if __name__ == "__main__":
    unittest.main()
