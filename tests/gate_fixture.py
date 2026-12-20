"""Shared test harness for soft safety gate and historical strict gate tests."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "hooks") not in sys.path:
    sys.path.insert(0, str(ROOT / "hooks"))

import catnest_gate as gate  # noqa: E402


class GateTestCase(unittest.TestCase):
    """Temporary workspace + registered root session helpers for catnest_gate."""

    strict_policy: dict | None = None

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.gate_dir = self.base / "gate_cache"
        env = patch.dict(
            os.environ,
            CATNEST_GATE_DIR=str(self.gate_dir),
            CATNEST_HOME=str(ROOT),
            CATNEST_GATE_ESCAPE="解除猫闸",
        )
        env.start()
        self.addCleanup(env.stop)

        self.ws = self.base / "workspace"
        self.nest = self.ws / ".catnest"
        for folder in ("canon", "open", "logs", "probes", "_state/dig"):
            (self.nest / folder).mkdir(parents=True, exist_ok=True)
        (self.nest / "boot.md").write_text(
            "# boot\n## 猫配方\n- `orange`：`canon/*.md`\n",
            encoding="utf-8",
        )
        if self.strict_policy is not None:
            self.write_policy(self.strict_policy)

        self.start = {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": "start"}
        self.root = self.session("root-cid", self.start)
        self.assemble = f'python3 "{ROOT}/catnest.py" --root "{self.nest}" assemble orange'
        self.tool(self.root, "run_command", "pass", CommandLine=self.assemble)

    def write_policy(self, policy: dict) -> None:
        (self.nest / "roles.json").write_text(
            json.dumps(policy, ensure_ascii=False),
            encoding="utf-8",
        )

    def enable_strict_mode(
        self,
        extra_roles: dict | None = None,
        *,
        test_debt: bool = False,
    ) -> None:
        policy: dict = {
            "defaults": {
                "enforcement_mode": "strict",
                "test_debt_gate_enabled": test_debt,
            }
        }
        if extra_roles:
            policy["roles"] = extra_roles
        self.write_policy(policy)

    def session(self, cid: str, *rows: dict) -> dict:
        path = self.base / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            json.dumps({**row, "step_index": i}, ensure_ascii=False)
            for i, row in enumerate(rows)
        ]
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return {"conversationId": cid, "cwd": str(self.ws), "transcriptPath": str(path)}

    def stamp(self, role: str, parent: str = "root-cid", body: str = "task") -> dict:
        return {
            "type": "SYSTEM_MESSAGE",
            "content": gate._issue_stamp(role, self.nest, parent) + body,
        }

    def tool(self, session: dict, tool_name: str, expected: str | None = None, **args) -> dict:
        result = gate.evaluate_pre_tool({**session, "toolCall": {"name": tool_name, "args": args}})
        if expected is not None:
            self.assertEqual(result["action"], expected, msg=result)
        return result

    def raw_events(self) -> str:
        ev_file = self.gate_dir / "events.jsonl"
        return ev_file.read_text(encoding="utf-8") if ev_file.is_file() else ""

    def events(self) -> list[dict]:
        return [json.loads(line) for line in self.raw_events().splitlines() if line.strip()]

    def event_pairs(self) -> list[tuple[str, str]]:
        return [(row["event"], row["rule"]) for row in self.events()]

    def assert_denied(self, session: dict, tool_name: str, expected_rule: str, **args) -> dict:
        before = len(self.events())
        result = self.tool(session, tool_name, "deny", **args)
        added = self.events()[before:]
        self.assertTrue(added, msg=f"expected deny event for {expected_rule}, got none")
        self.assertEqual((added[-1]["event"], added[-1]["rule"]), ("deny", expected_rule), msg=added)
        return result
