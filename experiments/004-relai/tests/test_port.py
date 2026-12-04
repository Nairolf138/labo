"""Integration checks at the file boundary, independent of the Pillow benchmark."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PortTest(unittest.TestCase):
    def test_domain_and_codegen(self):
        subprocess.run(["node", "tests/port_checks.mjs"], cwd=ROOT, check=True, timeout=30)

    def test_cli_batch_and_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            out = folder / "wasm"
            source = folder / "distance.lut"
            mask = folder / "mask.lut"
            source.write_bytes(bytes(abs(x - y) for x in range(256) for y in range(256)))
            mask.write_bytes(bytes(int(value > 24) for value in source.read_bytes()))
            command = ["node", "src/port.mjs", "--out", out, "--total-work", "250000", source, mask]
            result = subprocess.run(command, cwd=ROOT, capture_output=True, check=True)
            rows = [json.loads(line) for line in result.stdout.splitlines()]
            self.assertEqual([row["mode"] for row in rows], ["program", "palette"])
            self.assertLessEqual(sum(row["search"] + row["probes"] for row in rows), 250000)
            for row in rows:
                self.assertEqual(row["wasmChecks"], 65536)
                self.assertEqual((out / row["file"]).stat().st_size, row["bytes"])
            # An invalid replacement cannot overwrite the last successful port.
            previous = (out / "distance.wasm").read_bytes()
            source.write_bytes(b"short")
            failed = subprocess.run(command, cwd=ROOT, capture_output=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual((out / "distance.wasm").read_bytes(), previous)
