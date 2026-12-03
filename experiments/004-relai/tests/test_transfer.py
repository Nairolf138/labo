"""Cross-process transfer, synthesis and exhaustive certification through the CLI."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def node(*args, data=b''):
    return subprocess.run(['node', *args], input=data, capture_output=True, cwd=ROOT, timeout=30)


class TransferTest(unittest.TestCase):
    def test_learn_transmit_and_solve(self):
        packet = node('transfer.mjs', 'learn')
        self.assertEqual(packet.returncode, 0, packet.stderr)
        received = node('transfer.mjs', 'receive', data=packet.stdout)
        self.assertEqual(received.returncode, 0, received.stderr)
        self.assertTrue(all(t['status'] == 'exact' for t in json.loads(received.stdout)))
        # Only the packet crosses into the new solver process.
        examples = [[0, 0, 0], [1, 0, 1], [0, 2, 2], [4, 10, 6], [10, 4, 6]]
        with tempfile.TemporaryDirectory() as folder:
            fragment = Path(folder) / 'fragment.relai'
            fragment.write_bytes(packet.stdout)
            answer = node('src/solve.mjs', fragment, data=json.dumps({'examples': examples}).encode())
        self.assertEqual(answer.returncode, 0, answer.stderr)
        result = node('src/receiver.mjs', '73', '127', data=answer.stdout)
        self.assertEqual(result.stdout.strip(), b'54')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_candidate_on_bad_input_or_insufficient_budget(self):
        for task in [{'examples': [[0, 256, 1]]}, {'examples': [[0, 0, 9]], 'budget': 1}]:
            result = node('src/solve.mjs', data=json.dumps(task).encode())
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)

    def test_import_and_cost_accounting(self):
        result = node('tests/transfer_checks.mjs')
        self.assertEqual(result.returncode, 0, result.stderr)
