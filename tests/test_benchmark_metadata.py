"""Read-only checks for benchmark snapshot privacy and disk safeguards."""
import ast
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bench'))
from heavy.run import GIB, run, snapshot


class BenchmarkMetadataTests(unittest.TestCase):
    def test_snapshot_omits_session_metadata(self):
        with patch('heavy.run.command', side_effect=['swap usage', '2']):
            self.assertEqual(snapshot(), {'swap': 'swap usage', 'pressure': 2})

    def test_disk_safeguards_remain_live(self):
        for name in ('heavy/run.py', 'real/run.py'):
            path = ROOT / 'bench' / name
            if not path.exists():
                continue  # The optional real-workload suite may be untracked.
            with self.subTest(name=name):
                tree = ast.parse(path.read_text())
                checks = [node.test for node in ast.walk(tree) if isinstance(node, ast.If)]
                checks = [ast.unparse(node) for node in checks]
                self.assertTrue(any('disk_usage' in check and '13 * GIB' in check
                                    for check in checks))
                self.assertTrue(any('disk_usage' in check and '10 * GIB' in check
                                    for check in checks))

    def test_unsafe_preflight_stops_before_launch(self):
        for free, pressure in ((12 * GIB, 1), (20 * GIB, 4)):
            with self.subTest(free=free, pressure=pressure), tempfile.TemporaryDirectory() as tmp:
                with patch('heavy.run.snapshot', return_value={'swap': 'usage', 'pressure': pressure}), \
                     patch('heavy.run.shutil.disk_usage', return_value=SimpleNamespace(free=free)), \
                     patch('heavy.run.sp.Popen') as launch:
                    with self.assertRaisesRegex(RuntimeError, 'unsafe to start'):
                        run(Path(tmp), Path(tmp), 1, 'parallel', 'preflight', 1)
                    launch.assert_not_called()

    def test_saved_results_omit_session_metadata(self):
        def check(value):
            if isinstance(value, dict):
                self.assertNotIn('utc', value)
                self.assertNotIn('disk', value)
                for item in value.values():
                    check(item)
            elif isinstance(value, list):
                for item in value:
                    check(item)

        for folder in ('results', 'heavy/results', 'v2/results', 'real/results'):
            for path in (ROOT / 'bench' / folder).glob('*.json*'):
                with self.subTest(path=path):
                    raw = path.read_text()
                    check([json.loads(line) for line in raw.splitlines()]
                          if path.suffix == '.jsonl' else json.loads(raw))


if __name__ == '__main__':
    unittest.main()
