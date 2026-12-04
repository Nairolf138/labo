"""Test the recipient against corrupted proof data and substituted executables."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from pysat.solvers import Glucose4
import wasmtime as wasm

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples/u32"
sys.path.insert(0, str(ROOT / "src"))
from bit_cnf import Circuit
from check_certificate import check_steps, header, verify
from make_certificate import prove
from wasm32 import WasmProgram, interpret


class CertificateTest(unittest.TestCase):
    def test_check_simple_refutation(self):
        clauses = [(1, 2), (-1, 2), (1, -2), (-1, -2)]
        proof = [([2], [1, 2]), ([], [5, 3, 4])]
        check_steps(2, clauses, proof)
        for invalid in [
            [([2], [1, 5]), proof[1]],
            [([2], [1, 1]), proof[1]],
            [([2], [1]), proof[1]],
            [([2], [1, 2, 3]), proof[1]],
            [([], [1])],
            proof[:1],
            proof + [([], [6])],
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check_steps(2, clauses, invalid)

    def test_reject_substitution_even_with_a_rewritten_header(self):
        reference, correct, changed = [
            WasmProgram.load(FIXTURES / f"{name}.wat") for name in ("mean", "mean32", "mean-rare")
        ]
        proof, report = prove(reference, correct, 20000)
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report, verify(reference, correct, proof))
        with self.assertRaisesRegex(ValueError, "does not match"):
            verify(reference, changed, proof)
        rows = proof.splitlines()
        rows[0] = json.dumps(header(reference, changed)).encode()
        with self.assertRaises(ValueError):
            verify(reference, changed, b"\n".join(rows))
        with self.assertRaises(ValueError):
            verify(reference, correct, b"\n".join(proof.splitlines()[:-1]))
        data, mismatch = prove(reference, changed, 20000)
        self.assertIsNone(data)
        self.assertEqual(mismatch["witness"], {
            "x": 0x12345678, "y": 0x9ABCDEF0, "reference": 1450744500, "candidate": 1450744501,
        })

    def test_circuit_matches_wasmtime(self):
        programs = [WasmProgram.load(path) for path in sorted(FIXTURES.glob("*.wat"))]
        for body in [
            "local.get 0 local.get 1 i32.shr_u",
            "local.get 0 i64.extend_i32_u local.get 1 i64.extend_i32_u i64.shr_u i32.wrap_i64",
            "local.get 1 local.get 0 i32.lt_u",
        ]:
            programs.append(WasmProgram(wasm.wat2wasm(
                f'(module (func (export "apply") (param i32 i32) (result i32) {body}))'
            )))
        for program in programs:
            circuit = Circuit()
            outputs = interpret(program.body, circuit)
            with Glucose4(bootstrap_with=circuit.clauses) as solver:
                for x, y in [(0, 0), (3, 32), (0xFFFFFFFF, 64), (0xFFFFFFFF, 0xFFFFFFFF),
                             (0x80000000, 0x7FFFFFFF), (0x12345678, 0x9ABCDEF0)]:
                    assumptions = [
                        lit if (value >> i) & 1 else -lit
                        for value, wires in zip((x, y), circuit.inputs)
                        for i, lit in enumerate(wires)
                    ]
                    self.assertTrue(solver.solve(assumptions=assumptions))
                    model = set(solver.get_model())
                    actual = sum((lit in model) << i for i, lit in enumerate(outputs))
                    self.assertEqual(actual, program.run(x, y))

    def test_solver_free_cli_validates_the_fitted_alert(self):
        fixtures = FIXTURES
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            packet = subprocess.check_output(["node", ROOT / "transfer.mjs", "learn"])
            lifted = subprocess.check_output(["node", ROOT / "src/lift32.mjs"], input=packet)
            basis = folder / "distance.wasm"
            basis.write_bytes(lifted)
            alert = folder / "alert.wasm"
            certificate = folder / "proof.jsonl"
            reference = folder / "reference.wasm"
            reference.write_bytes(wasm.wat2wasm((fixtures / "alert.wat").read_bytes()))
            subprocess.run([sys.executable, ROOT / "src/verify32.py", "fit", reference, basis,
                            "--out", alert], capture_output=True, check=True, timeout=30)
            cmd = [sys.executable, ROOT / "src/make_certificate.py", reference, alert, "--out", certificate]
            made = subprocess.check_output(cmd, timeout=30)
            # Refuse imports of either solver during validation.
            script = """
import runpy, sys
class Forbidden:
    def find_spec(self, name, *_):
        if name in ('pysat', 'z3'):
            raise ImportError(name)
sys.meta_path.insert(0, Forbidden())
sys.argv.pop(0)
sys.path.insert(0, sys.argv[1])
sys.argv.pop(1)
runpy.run_path(sys.argv[0], run_name="__main__")
"""
            check = [sys.executable, "-c", script, ROOT / "src/check_certificate.py",
                     ROOT / "src", reference, alert, certificate]
            self.assertEqual(json.loads(made), json.loads(subprocess.check_output(check, timeout=30)))
            certificate.write_bytes(certificate.read_bytes() + b"[[],[1]]\n")
            rejected = subprocess.run(check, capture_output=True, timeout=30)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(json.loads(rejected.stdout)["status"], "rejected")
