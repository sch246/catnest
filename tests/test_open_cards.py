"""Open cards are visible to reviewers, never to the blind writer."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / 'catnest.py'


class OpenCards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'boot.md').touch()
        (self.root / 'canon').mkdir()
        (self.root / 'open' / 'nested').mkdir(parents=True)
        for node, ref in [('PERIOD', ''), ('LABEL', '依赖：PERIOD'), ('DESK', '')]:
            (self.root / 'canon' / f'{node}.md').write_text(
                f'# {node}\n<!-- id: {node} -->\n\n当前规则。\n\n## 参考\n{ref}\n')
        self.card = self.root / 'open/nested/reservation.md'
        self.card.write_text('# 预约借期\n关联：LABEL\n- **关联**：LABEL、MISSING\n```\n关联：DESK\n```\n')
        (self.root / 'open/general.md').write_text('# 未关联需求\n')

    def cli(self, *args):
        return subprocess.check_output([sys.executable, CLI, '--root', self.root, *args], text=True)

    def test_review_and_impact_have_different_scopes(self):
        self.assertIn('未关联需求', self.cli('review'))
        listed = self.cli('impact', 'PERIOD')
        self.assertEqual(listed.count('open/nested/reservation.md'), 1)
        self.assertIn('MISSING：节点不存在', listed)
        self.assertNotIn('未关联需求', listed)
        self.assertNotIn('预约借期', self.cli('review', 'PERIOD'))
        self.assertNotIn('预约借期', self.cli('review', 'DESK'))
        self.assertIn('预约借期', self.cli('review', 'LABEL'))

    def test_edits_to_open_do_not_change_package(self):
        before = self.cli('assemble', '--node', 'LABEL')
        self.assertNotIn('预约借期', before)
        self.card.write_text('# 新差异\n关联：PERIOD\n')
        self.assertEqual(before, self.cli('assemble', '--node', 'LABEL'))
        self.assertIn('新差异', self.cli('review', 'PERIOD'))
