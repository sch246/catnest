import argparse
import contextlib
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from catnest_lib import intent_graph as ig  # noqa: E402

ATOMS = """### [A] 根意图
- **性质**：`[裁决]`
- **断言**：A 管入口。
- **证据**：`module/src/main/java/x/A.java#L1-L5`
- **上级**：无
- **依赖**：无
- **scope**：`module/src/**`
- **死亡条件**：入口消失。

A 的自由正文。
函数签名允许：`void apply(Context ctx)`。

### [B] 子意图
- **性质**：`[裁决]`
- **断言**：B 依赖 A。
- **来由**：`logs/a.md#L1`
- **上级**：A
- **依赖**：A
- **scope**：`module/src/**`
- **死亡条件**：A 失效。

B 的自由正文。

### [C] 下游
- **性质**：`[裁决]`
- **断言**：C 依赖 B。
- **来由**：`logs/b.md#L1`
- **上级**：B
- **依赖**：B
- **scope**：`module/src/test/**`
- **死亡条件**：B 失效。

C 的自由正文。

### [D] 另一根
- **性质**：`[裁决]`
- **断言**：D 也映射 A 的代码。
- **来由**：`module/src/main/java/x/A.java#L7`
- **上级**：无
- **依赖**：A
- **scope**：无
- **死亡条件**：A 消失。

D 的自由正文。
"""

PAGE_FIXTURE = {
    "INDEX.md": """# 总图
<!-- id: ROOT -->

根契约：入口在 `void main()`。

## 分工
- POLL 只管投票入口。

## 参考
- **性质**：`[裁决]`
- **断言**：总图管入口。
- **证据**：`module/src/main/java/x/A.java#L1-L5`
- **scope**：`module/src/**`
- **死亡条件**：入口消失。
""",
    "POLL.md": """# 投票入口
<!-- id: POLL -->

契约正文第一行。
实现：`void poll()`。

```text
## 这段在代码围栏里，不是二级标题
```

## 参考
- **上级**：NOT_A_PARENT
- **依赖**：ORDER
- **性质**：`[河岸]`
- **证据**：`module/src/main/java/x/A.java#L20-L22`
- **scope**：`module/src/main/**`
- **死亡条件**：投票入口消失。
""",
    "order/INDEX.md": """# 订单
<!-- id: ORDER -->

订单契约。

## 参考
- **上级**：POLL
- **性质**：`[裁决]`
- **证据**：`module/src/main/java/x/C.java#L1-L3`
- **scope**：`module/src/main/java/**`
- **死亡条件**：订单消失。
""",
    "order/ship.md": """# 发货
<!-- id: SHIP -->

发货契约。

## 参考
- **依赖**：ORDER
- **性质**：`[事实]`
- **死亡条件**：订单消失。
""",
    "legacy/00.md": """### [OLD] 老窝
- **性质**：`[裁决]`
- **断言**：老窝仍在。
- **上级**：无
- **依赖**：无
- **scope**：无
- **死亡条件**：老窝消失。

老自由正文。
""",
}


def _tree_entries(out: str) -> list[tuple[int, str]]:
    entries: list[tuple[int, str]] = []
    for line in out.splitlines():
        m = re.match(r"^( *)- \[([A-Z0-9_]+)\]", line)
        if m:
            entries.append((len(m.group(1)), m.group(2)))
    return entries


def _impact_sections(out: str) -> dict[str, tuple[int, set[str]]]:
    sections: dict[str, tuple[int, set[str]]] = {}
    current: str | None = None
    for line in out.splitlines():
        hdr = re.match(r"^([^（(：:]+)[（(](\d+)[）)]", line.strip())
        if hdr:
            current = hdr.group(1).strip()
            sections[current] = (int(hdr.group(2)), set())
            continue
        if current is not None and line.lstrip().startswith("- "):
            sections[current][1].update(re.findall(r"\[([A-Z0-9_]+)\]", line))
    return sections


class TestIntentGraph(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.nest = self.base / "nest"
        (self.nest / "canon").mkdir(parents=True)
        (self.nest / "open").mkdir(parents=True)
        (self.nest / "canon" / "01.md").write_text(ATOMS, encoding="utf-8")
        (self.nest / "open" / "01.md").write_text("# open\n", encoding="utf-8")
        self.repo = self.base / "repo"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make_repo(self) -> None:
        for rel in (
            "module/src/main/java/x/A.java",
            "module/src/main/java/x/B.java",
            "module/src/main/java/x/C.java",
            "other/src/main/java/y/Y.java",
            "src/main/java/top/Top.java",
        ):
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("class X {}\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "init", "-q"], check=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "config", "user.email", "t@example.com"],
            check=True,
        )
        subprocess.run(
            ["git", "-C", str(self.repo), "config", "user.name", "t"],
            check=True,
        )
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", "init"], check=True)

    def _run(self, fn, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = fn(self.nest, *args)
        return rc, buf.getvalue()

    def _write_pages(self, **overrides: str) -> None:
        for rel, text in PAGE_FIXTURE.items():
            if rel in overrides:
                text = overrides[rel]
            path = self.nest / "canon" / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_legacy_tree_impact_and_bundle(self) -> None:
        rc, out = self._run(ig.cmd_tree, argparse.Namespace(node=None))
        self.assertEqual(rc, 0)
        self.assertEqual(_tree_entries(out), [(0, "A"), (2, "B"), (4, "C"), (0, "D")])

        rc, out = self._run(ig.cmd_tree, argparse.Namespace(node="C"))
        self.assertEqual(rc, 0)
        self.assertEqual(_tree_entries(out), [(0, "C")])

        rc, out = self._run(ig.cmd_impact, argparse.Namespace(target="B"))
        self.assertEqual(rc, 0)
        sec_b = _impact_sections(out)
        self.assertEqual(sec_b["直接依赖者"], (1, {"C"}))
        self.assertEqual(sec_b["传递依赖者"], (0, set()))
        self.assertNotIn("A", sec_b["直接依赖者"][1])  # 树父不是依赖

        rc, out = self._run(ig.cmd_impact, argparse.Namespace(target="A"))
        self.assertEqual(rc, 0)
        sec_a = _impact_sections(out)
        self.assertEqual(sec_a["直接依赖者"], (2, {"B", "D"}))
        self.assertEqual(sec_a["传递依赖者"], (1, {"C"}))

        rc, out = self._run(
            ig.cmd_impact,
            argparse.Namespace(target="module/src/main/java/x/A.java#L1-L5"),
        )
        self.assertEqual(rc, 0)
        sec_file = _impact_sections(out)
        self.assertIn("已映射", out)
        self.assertEqual(sec_file["映射节点"], (2, {"A", "D"}))
        self.assertEqual(sec_file["直接消费者"], (2, {"B", "D"}))
        self.assertEqual(sec_file["传递消费者"], (1, {"C"}))

        rc, out = self._run(
            ig.cmd_impact,
            argparse.Namespace(target="module/src/main/java/x/B.java"),
        )
        self.assertEqual(rc, 0)
        self.assertIn("未映射", out)
        self.assertIn("scope", out)
        self.assertNotIn("不在", out)

        text, locks = ig.bundle(self.nest, "C")
        self.assertIn("### [C]\n\n断言：C 依赖 B。", text)
        self.assertIn("### [B]\n\n断言：B 依赖 A。", text)
        self.assertNotIn("下游", text)  # 块头只用稳定 ID
        self.assertNotIn("[A]", text)  # 只含一跳依赖
        self.assertNotIn("module/src/main/java", text)
        self.assertNotIn("证据", text)
        self.assertNotIn("[B] 子意图", text)
        self.assertEqual(list(locks), ["C", "B"])

    def test_bundle_fails_closed(self) -> None:
        path = self.nest / "canon" / "01.md"
        path.write_text(
            ATOMS.replace("B 的自由正文。", "B 的自由正文。\n见 module/src/main/java/x/A.java#L1。"),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, r"\[B\].*body line"):
            ig.bundle(self.nest, "B")

        path.write_text(
            ATOMS.replace("B 的自由正文。", "B 的自由正文。\n```\nold\n```"),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "fenced code block"):
            ig.bundle(self.nest, "B")

        path.write_text(
            ATOMS.replace("- **断言**：B 依赖 A。\n", ""),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "missing"):
            ig.bundle(self.nest, "B")

    def test_coverage_counts_detail_and_commit_denominator(self) -> None:
        self._make_repo()
        rc, out = self._run(
            ig.cmd_coverage,
            argparse.Namespace(repo=str(self.repo), ref="HEAD"),
        )
        self.assertEqual(rc, 0)
        # 人读输出只确认结构和口径；数字全部从结构化 JSON 读。
        self.assertIn("覆盖：", out)
        self.assertIn("意图覆盖：", out)
        self.assertIn("代码覆盖：", out)
        self.assertIn("说明：scope 不是证据", out)
        self.assertNotIn("code_anchored", out)
        self.assertNotIn("canon_anchored", out)

        match = re.search(r"^缓存：(\S+)", out, re.M)
        self.assertIsNotNone(match)
        cache = self.nest / match.group(1)
        self.assertTrue(cache.is_file())
        data = json.loads(cache.read_text("utf-8"))
        self.assertEqual(data["kind"], "coverage-detail")
        self.assertEqual(data["commit"], subprocess.run(
            ["git", "-C", str(self.repo), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip())
        self.assertNotIn("verdict", data)
        self.assertNotIn("status", data)
        counts = data["counts"]
        self.assertEqual(counts["total"], 5)
        self.assertEqual(counts["covered"], 2)
        self.assertEqual(counts["uncovered"], 3)
        self.assertEqual(counts["canon_total"], 4)
        self.assertEqual(counts["canon_anchored"], 2)
        self.assertEqual(counts["canon_unmapped"], 2)
        self.assertEqual(counts["canon_scope_only"], 2)
        self.assertEqual(counts["open_total"], 1)
        self.assertEqual(counts["open_uncovered"], 1)
        self.assertEqual(counts["code_total"], 5)
        self.assertEqual(counts["code_scoped"], 3)
        self.assertEqual(counts["code_anchored"], 1)
        self.assertEqual(counts["code_unmapped"], 4)
        self.assertEqual(counts["code_out_of_scope"], 2)
        self.assertEqual(counts["code_unmapped_in_scope"], 2)
        self.assertEqual(counts["code_unmapped_out_of_scope"], 2)
        self.assertEqual(counts["dangling_scopes"], 1)
        self.assertEqual(len(data["code_files"]), 5)
        self.assertEqual(len(data["open_items"]), 1)
        self.assertIn("module/src/main/java/x/B.java", {row["path"] for row in data["code_files"]})

        # 工作树里新增一个未提交的 Java 文件，提交分母不能跟着变。
        extra = self.repo / "module/src/main/java/x/Extra.java"
        extra.write_text("class Extra {}\n", encoding="utf-8")
        rc, out = self._run(
            ig.cmd_coverage,
            argparse.Namespace(repo=str(self.repo), ref="HEAD"),
        )
        refreshed = json.loads(cache.read_text("utf-8"))
        self.assertEqual(refreshed["counts"]["code_total"], 5)
        self.assertEqual(len(refreshed["code_files"]), 5)

        path = self.nest / "canon" / "01.md"
        path.write_text(
            ATOMS.replace("- **来由**：`module/src/main/java/x/A.java#L7`\n", ""),
            encoding="utf-8",
        )
        rc, out = self._run(
            ig.cmd_coverage,
            argparse.Namespace(repo=str(self.repo), ref="HEAD"),
        )
        self.assertEqual(rc, 0)
        refreshed = json.loads(cache.read_text("utf-8"))
        self.assertEqual(refreshed["counts"]["covered"], 1)
        self.assertEqual(refreshed["counts"]["canon_anchored"], 1)
        self.assertEqual(refreshed["counts"]["uncovered"], 4)
        self.assertEqual(refreshed["counts"]["canon_scope_only"], 2)

        with self.assertRaisesRegex(ValueError, "unknown coverage ref"):
            self._run(
                ig.cmd_coverage,
                argparse.Namespace(repo=str(self.repo), ref="NO_SUCH_REF"),
            )

    def test_validation_errors_and_mutual_dependencies(self) -> None:
        path = self.nest / "canon" / "01.md"

        path.write_text(
            "### [A] a\n- **断言**：x\n- **死亡条件**：y\n\n"
            "### [A] dup\n- **断言**：x\n- **死亡条件**：y\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "duplicate atom id"):
            ig.IntentGraph(self.nest)

        path.write_text(
            "### [A] a\n- **断言**：x\n- **依赖**：NOPE\n- **死亡条件**：y\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "unknown 依赖"):
            ig.IntentGraph(self.nest)

        path.write_text(
            "### [A] a\n- **断言**：x\n- **上级**：NOPE\n- **死亡条件**：y\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "unknown 上级"):
            ig.IntentGraph(self.nest)

        path.write_text(
            "### [A] a\n- **断言**：x\n- **上级**：B\n- **死亡条件**：y\n\n"
            "### [B] b\n- **断言**：x\n- **上级**：A\n- **死亡条件**：y\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "parent cycle"):
            ig.IntentGraph(self.nest)

        path.write_text(
            "### [A] a\n- **断言**：x\n- **依赖**：A\n- **死亡条件**：y\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "depends on itself"):
            ig.IntentGraph(self.nest)

        path.write_text(
            "### [A] a\n- **断言**：x\n- **依赖**：B\n- **死亡条件**：y\n\n"
            "### [B] b\n- **断言**：x\n- **依赖**：A\n- **死亡条件**：y\n",
            encoding="utf-8",
        )
        graph = ig.IntentGraph(self.nest)
        self.assertEqual(graph.direct_dependents("A"), ["B"])
        self.assertEqual(graph.indirect_dependents("A"), [])

    def test_fractal_pages_tree_and_parent_by_path(self) -> None:
        self._write_pages()
        graph = ig.IntentGraph(self.nest)

        self.assertEqual(graph.parent_of["POLL"], "ROOT")
        self.assertEqual(graph.parent_of["ORDER"], "ROOT")  # 参考里的“上级：POLL”不抢权
        self.assertEqual(graph.parent_of["SHIP"], "ORDER")
        self.assertEqual(graph.by_id["ORDER"]["parents"], [])
        self.assertEqual(graph.by_id["ORDER"]["declared_parents"], ["POLL"])
        self.assertEqual(graph.by_id["POLL"]["declared_parents"], ["NOT_A_PARENT"])

        rc, out = self._run(ig.cmd_tree, argparse.Namespace(node=None))
        self.assertEqual(rc, 0)
        self.assertEqual(
            _tree_entries(out),
            [
                (0, "A"), (2, "B"), (4, "C"), (0, "D"),
                (0, "OLD"), (0, "ROOT"), (2, "ORDER"), (4, "SHIP"), (2, "POLL"),
            ],
        )

    def test_page_contract_ends_at_fence_aware_h2_and_hides_metadata(self) -> None:
        self._write_pages()
        graph = ig.IntentGraph(self.nest)
        contract = graph.by_id["POLL"]["contract"]
        self.assertTrue(contract.startswith("契约正文第一行。"))
        self.assertIn("```text", contract)
        self.assertIn("## 这段在代码围栏里，不是二级标题", contract)
        self.assertNotIn("## 参考", contract)
        self.assertNotIn("证据", contract)
        self.assertNotIn("scope", contract)
        self.assertNotIn("上级", contract)

        text, locks = ig.bundle(self.nest, "POLL")
        self.assertIn("### [POLL]\n\n契约正文第一行。", text)
        self.assertIn("## 这段在代码围栏里，不是二级标题", text)
        self.assertNotIn("# 投票入口", text)
        self.assertNotIn("证据", text)
        self.assertNotIn("NOT_A_PARENT", text)
        self.assertEqual(list(locks), ["POLL", "ORDER"])
        self.assertEqual(locks["POLL"], hashlib.sha256(contract.encode("utf-8")).hexdigest())

    def test_bundle_lock_ignores_metadata_and_line_churn(self) -> None:
        self._write_pages()
        first_text, first_locks = ig.bundle(self.nest, "POLL")

        poll = self.nest / "canon" / "POLL.md"
        changed = poll.read_text("utf-8")
        changed = changed.replace(
            "- **证据**：`module/src/main/java/x/A.java#L20-L22`",
            "- **证据**：`module/src/main/java/x/A.java#L90-L99`",
        )
        changed = changed.replace("- POLL 只管投票入口。", "- POLL 的导航改一行。")
        poll.write_text(changed, encoding="utf-8")

        second_text, second_locks = ig.bundle(self.nest, "POLL")
        self.assertEqual(first_text, second_text)
        self.assertEqual(first_locks, second_locks)

        poll.write_text(
            poll.read_text("utf-8").replace("# 投票入口", "# 投票入口改名"),
            encoding="utf-8",
        )
        titled_text, titled_locks = ig.bundle(self.nest, "POLL")
        self.assertEqual(titled_text, first_text)  # 标题只是展示，不进包
        self.assertEqual(titled_locks, first_locks)

        changed = poll.read_text("utf-8").replace(
            "契约正文第一行。", "契约正文第一行改。"
        )
        poll.write_text(changed, encoding="utf-8")
        third_text, third_locks = ig.bundle(self.nest, "POLL")
        self.assertNotEqual(first_text, third_text)
        self.assertNotEqual(first_locks["POLL"], third_locks["POLL"])

    def test_indirect_dependents_full_depth_and_cycle_safe(self) -> None:
        (self.nest / "canon" / "01.md").write_text(
            "### [A] a\n- **断言**：x\n- **依赖**：无\n- **死亡条件**：y\n\n"
            "### [B] b\n- **断言**：x\n- **依赖**：A\n- **死亡条件**：y\n\n"
            "### [C] c\n- **断言**：x\n- **依赖**：B\n- **死亡条件**：y\n\n"
            "### [D] d\n- **断言**：x\n- **依赖**：C\n- **死亡条件**：y\n\n"
            "### [X] x\n- **断言**：x\n- **依赖**：Y\n- **死亡条件**：y\n\n"
            "### [Y] y\n- **断言**：x\n- **依赖**：X\n- **死亡条件**：y\n\n"
            "### [Z] z\n- **断言**：x\n- **依赖**：Y\n- **死亡条件**：y\n",
            encoding="utf-8",
        )
        graph = ig.IntentGraph(self.nest)
        self.assertEqual(graph.direct_dependents("A"), ["B"])
        self.assertEqual(graph.indirect_dependents("A"), ["C", "D"])
        self.assertEqual(graph.direct_dependents("X"), ["Y"])
        self.assertEqual(graph.indirect_dependents("X"), ["Z"])

    def test_page_without_title_is_rejected(self) -> None:
        bad = self.nest / "canon" / "bad.md"
        bad.write_text("<!-- id: BAD -->\n\n正文。\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "no `# title`"):
            ig.IntentGraph(self.nest)

    def test_tree_accepts_page_path(self) -> None:
        self._write_pages()
        rc, out = self._run(
            ig.cmd_tree,
            argparse.Namespace(node="canon/order/INDEX.md"),
        )
        self.assertEqual(rc, 0)
        self.assertEqual(_tree_entries(out), [(0, "ORDER"), (2, "SHIP")])

    def test_multiple_top_level_folders_without_root_index(self) -> None:
        multi = self.base / "multi"
        (multi / "canon" / "workshop").mkdir(parents=True)
        (multi / "canon" / "garden").mkdir(parents=True)
        (multi / "canon" / "workshop" / "INDEX.md").write_text(
            "# 工坊\n<!-- id: WORKSHOP -->\n\n契约。\n", encoding="utf-8"
        )
        (multi / "canon" / "garden" / "INDEX.md").write_text(
            "# 菜园\n<!-- id: GARDEN -->\n\n契约。\n", encoding="utf-8"
        )
        graph = ig.IntentGraph(multi)
        self.assertEqual(sorted(graph.roots), ["GARDEN", "WORKSHOP"])
        self.assertIsNone(graph.parent_of["GARDEN"])
        self.assertIsNone(graph.parent_of["WORKSHOP"])

    def test_orphan_and_bad_page_shapes_are_rejected(self) -> None:
        self._write_pages()
        deep = self.nest / "canon" / "deep"
        deep.mkdir()
        (deep / "leaf.md").write_text(
            "# 孤儿\n<!-- id: ORPHAN -->\n\n契约。\n", encoding="utf-8"
        )
        with self.assertRaisesRegex(ValueError, r"orphan.*deep/INDEX.md"):
            ig.IntentGraph(self.nest)

        (deep / "INDEX.md").write_text("# 坏索引\n\n没有 id。\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "missing"):
            ig.IntentGraph(self.nest)

        (deep / "INDEX.md").write_text(
            "# 双节点\n<!-- id: ONE -->\n<!-- id: TWO -->\n\n契约。\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "one node per page"):
            ig.IntentGraph(self.nest)

        (deep / "INDEX.md").write_text(
            "# 晚标记\n\n## 参考\n<!-- id: LATE -->\n- **性质**：`[裁决]`\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "before the first"):
            ig.IntentGraph(self.nest)

        (deep / "INDEX.md").write_text(
            "# 空契约\n<!-- id: EMPTY -->\n\n## 参考\n- **性质**：`[裁决]`\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "empty"):
            ig.IntentGraph(self.nest)

        (deep / "INDEX.md").write_text(
            "# 晚标记\n正文先出现。\n<!-- id: LATE -->\n\n契约。\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "directly follow"):
            ig.IntentGraph(self.nest)


if __name__ == "__main__":
    unittest.main()
