"""独立临时窝的 CLI 集成测试：accept 必须独立裁判通过才登记，且不误盖章。

只从命令行观察行为，不导入 catnest_lib，避免用实现自证实现。
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "catnest.py"
JUDGE_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "probe_loan_label.py"

INDEX_PAGE = """# DEMO 演示入口
<!-- id: DEMO -->

这一窝只用来验证验收流程。
"""

LABEL_PAGE = """# LABEL 借期标签
<!-- id: LABEL -->

书架标签显示当前借期：普通书与预约书 7 天，参考书 3 天。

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

VALID_CANDIDATE = """def loan_days(category: str = "general") -> int:
    return 3 if category == "reference" else 7
"""

WRONG_CANDIDATE = """def loan_days(category: str = "general") -> int:
    return 8
"""

COMMENT_ONLY_CANDIDATE = """# def loan_days(category: str = "general") -> int:
#     return 3 if category == "reference" else 7
DOC = "loan_days('general') == 7; loan_days('reference') == 3"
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
        self.write("probes/probe_label.py", JUDGE_FIXTURE.read_text(encoding="utf-8"))
        self.write("artifacts/answer.py", VALID_CANDIDATE)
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

    def receipts(self) -> list[dict]:
        prefix = "<!-- witness-v1 "
        found: list[dict] = []
        for path in sorted((self.nest / "logs").glob("*.md")):
            for line in path.read_text("utf-8").splitlines():
                if line.startswith(prefix):
                    found.append(json.loads(line.removeprefix(prefix).removesuffix(" -->").strip()))
        return found

    def accept_initial(self) -> None:
        proc = self.accept(self.package())
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        recs = self.receipts()
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["node"], "LABEL")
        self.assertEqual(set(recs[0]["atoms"]), {"LABEL", "ORDER"})
        self.assertIn("[LABEL]", proc.stdout)
        self.assertNotIn("witness", proc.stdout.lower())

    # -- cases ---------------------------------------------------------
    def test_check_before_accept_says_pending(self) -> None:
        proc = self.check()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("待验收", proc.stdout)
        self.assertIn("0/1", proc.stdout, "没验收的探针不能算通过")
        self.assertNotIn("1/1", proc.stdout)

    def test_failed_and_non_executing_candidates_are_not_recorded(self) -> None:
        for label, body in (("wrong-return", WRONG_CANDIDATE), ("comment-only", COMMENT_ONLY_CANDIDATE)):
            with self.subTest(case=label):
                self.write("artifacts/answer.py", body)
                proc = self.accept(self.package())
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("[LABEL]", proc.stdout)
                self.assertEqual(len(self.receipts()), 0, f"{label}: 裁判没过不该留回执")

    def test_reference_and_scope_edits_keep_acceptance(self) -> None:
        self.accept_initial()
        before = self.package().read_bytes()

        self.edit("canon/LABEL.md", "Label.java#L10-L20", "Label.java#L10-L30")
        self.edit("canon/LABEL.md", "`src/main/java/demo/**`", "`src/main/java/demo/*.java`")
        self.edit("canon/ORDER.md", "Order.java#L1-L8", "Order.java#L1-L12")

        self.assertEqual(self.package().read_bytes(), before, "参考区不该进入派发包")
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("1/1", proc.stdout)
        self.assertNotIn("契约已变", proc.stdout)
        self.assertNotIn("待验收", proc.stdout)
        self.assertEqual(len(self.receipts()), 1)

    def test_self_contract_change_names_node(self) -> None:
        self.accept_initial()
        self.edit(
            "canon/LABEL.md",
            "书架标签显示当前借期：普通书与预约书 7 天，参考书 3 天。",
            "书架标签显示当前借期和到期日期：普通书与预约书 7 天，参考书 3 天。",
        )
        proc = self.check()
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("契约已变", proc.stdout)
        self.assertIn("[LABEL]", proc.stdout)
        self.assertNotIn("[ORDER]", proc.stdout)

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
        self.assertIn("[ORDER]", proc.stdout)
        self.assertNotIn("[LABEL]", proc.stdout)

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
        before = len(self.receipts())

        stale = self.accept(old_package)
        self.assertEqual(stale.returncode, 2, stale.stdout + stale.stderr)
        self.assertIn("[LABEL]", stale.stdout)
        self.assertEqual(len(self.receipts()), before, "旧包不该被盖章")

        wrong = self.write("artifacts/other-answer.py", WRONG_CANDIDATE)
        mismatch = self.accept(new_package, wrong)
        self.assertEqual(mismatch.returncode, 2, mismatch.stdout + mismatch.stderr)
        self.assertIn("other-answer.py", mismatch.stdout)
        self.assertEqual(len(self.receipts()), before, "错交卷不该被盖章")

        fresh = self.accept(new_package)
        self.assertEqual(fresh.returncode, 0, fresh.stdout + fresh.stderr)
        self.assertEqual(len(self.receipts()), before + 1)
        self.assertEqual(self.check().returncode, 0)


if __name__ == "__main__":
    unittest.main()
