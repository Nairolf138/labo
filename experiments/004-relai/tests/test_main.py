import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("relai", ROOT / "src/main.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class RelaiTest(unittest.TestCase):
    def test_wire_and_execution(self):
        source = (ROOT / "examples/ecart.json").read_bytes()
        packet = subprocess.check_output([sys.executable, ROOT / "src/main.py"], input=source)
        self.assertEqual(packet.hex(), "01030001020001010203000a00040405")
        self.assertEqual(len(json.dumps(json.loads(source), separators=(",", ":"))), 42)
        report = subprocess.check_output(["node", ROOT / "tests/check.mjs"], input=packet)
        self.assertEqual(report.strip(), b"65536/65536")
        result = subprocess.check_output(["node", ROOT / "src/receiver.mjs", "12", "27"], input=packet)
        self.assertEqual(result.strip(), b"1")

    def test_encoder_limits(self):
        self.assertEqual(len(MODULE.encode([[0, 255, 0]] * 254)), 763)
        for nodes in [[], {}, [[0, 2]], [[True, 1, 0]], [[0, 256, 0]], [[0, -1, 0]],
                      [[0, 0, 1]], [[4, 2, 1]], [[5, 0, 0]], [[0, 0, 0]] * 255]:
            with self.subTest(nodes=nodes), self.assertRaises(ValueError):
                MODULE.encode(nodes)
