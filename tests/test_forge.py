import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "catnest.py"


def _run_cli(nest: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CLI), "--root", str(nest), *args],
        capture_output=True,
        text=True,
    )


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ForgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.nest = Path(self.tmp.name)
        _write(self.nest / "boot.md", "# demo\n")
        _write(
            self.nest / "canon/INDEX.md",
            "# 图书角总览\n<!-- id: LIB -->\n\n总规则。\n\n## 参考\n",
        )
        _write(
            self.nest / "canon/loan/INDEX.md",
            "# 借阅\n<!-- id: LOAN -->\n\n管借出与归还。\n",
        )
        _write(
            self.nest / "canon/loan/period.md",
            "# 借期\n<!-- id: PERIOD -->\n\n普通书借七天。预约书也借七天。\n\n## 参考\n- **证据**：`a.java#L1`\n",
        )
        _write(
            self.nest / "canon/shelf/INDEX.md",
            "# 书架\n<!-- id: SHELF -->\n\n管摆书。\n",
        )
        _write(
            self.nest / "canon/shelf/sort.md",
            "# 排序\n<!-- id: SORT -->\n\n按编号升序排。\n\n## 参考\n- **证据**：`b.java#L1`\n",
        )
        _write(
            self.nest / "canon/desk/INDEX.md",
            "# 前台\n<!-- id: DESK -->\n\n管登记。\n",
        )
        _write(
            self.nest / "canon/desk/notice.md",
            "# 通知\n<!-- id: NOTICE -->\n\n超期三天发邮件提醒。再超七天冻结借书卡。\n\n## 参考\n- **证据**：`c.java#L1`\n",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_cross_branch_sampling_prefers_distinct_branches_and_is_deterministic(self) -> None:
        r1 = _run_cli(self.nest, "forge", "--k", "3", "--seed", "7", "--json")
        r2 = _run_cli(self.nest, "forge", "--k", "3", "--seed", "7", "--json")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(r1.stdout, r2.stdout)
        data = json.loads(r1.stdout)
        selected = data["selected"]
        self.assertEqual(len(selected), 3)
        self.assertEqual(len({item["id"] for item in selected}), 3)
        self.assertEqual(len({item["branch"] for item in selected}), 3)
        self.assertEqual(set(data["branches"]), {"loan", "shelf", "desk"})

    def test_stats_excludes_reference_section_from_description_length(self) -> None:
        r = _run_cli(self.nest, "forge", "--stats", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        by_id = {n["id"]: n for n in data["nodes"]}
        # "普通书借七天。预约书也借七天。" -> 15 non-whitespace chars; ## 参考 excluded
        self.assertEqual(by_id["PERIOD"]["chars"], 15)
        self.assertEqual(by_id["PERIOD"]["sentences"], 2)

        # Adding text under ## 参考 must not change L(Model)
        period = self.nest / "canon/loan/period.md"
        period.write_text(period.read_text("utf-8") + "- **证据**：`extra.java#L99`\n", encoding="utf-8")
        r2 = _run_cli(self.nest, "forge", "--stats", "--json")
        by_id2 = {n["id"]: n for n in json.loads(r2.stdout)["nodes"]}
        self.assertEqual(by_id2["PERIOD"]["chars"], 15)

    def test_explicit_nodes_and_missing_node_error(self) -> None:
        r = _run_cli(self.nest, "forge", "--nodes", "PERIOD,NOTICE")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("## [PERIOD]", r.stdout)
        self.assertIn("## [NOTICE]", r.stdout)
        self.assertIn("L_before", r.stdout)

        bad = _run_cli(self.nest, "forge", "--nodes", "NO_SUCH_NODE")
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
