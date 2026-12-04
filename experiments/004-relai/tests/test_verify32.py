"""Regression tests for the binary verifier and its counterexample-guided fit."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic
import unittest

import wasmtime as wasm
import z3

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples/u32"
sys.path.insert(0, str(ROOT / "src"))
from verify32 import Program, U32, X, Y, check, fit


def module(body):
    return Program(wasm.wat2wasm(f'(module (func (export "apply") (param i32 i32) (result i32) {body}))'))


class Verify32Test(unittest.TestCase):
    def test_learn_lift_and_fit_file_boundary(self):
        packet = subprocess.check_output(["node", ROOT / "transfer.mjs", "learn"])
        lifted = subprocess.check_output(["node", ROOT / "src/lift32.mjs"], input=packet)
        with tempfile.TemporaryDirectory() as folder:
            basis = Path(folder) / "basis.wasm"
            result = Path(folder) / "alert.wasm"
            basis.write_bytes(lifted)
            cli = [sys.executable, ROOT / "src/verify32.py"]
            report = json.loads(subprocess.check_output([*cli, "fit", FIXTURES / "alert.wat", basis, "--out", result]))
            self.assertEqual(report["threshold"], 65537)
            self.assertLessEqual(len(report["attempts"]), 33)
            expected = report["attempts"][-1]
            self.assertEqual(expected["status"], "equivalent")
            query = Path(folder) / "query.smt2"
            replay = json.loads(subprocess.check_output([*cli, "check", FIXTURES / "alert.wat", result, "--smt2", query]))
            solver = z3.Solver()
            solver.from_file(str(query))
            self.assertEqual(solver.check(), z3.unsat)
            self.assertEqual(report["candidateSha256"], replay["candidateSha256"])
            self.assertEqual(replay, {k: v for k, v in expected.items() if k != "threshold"})
            existing = result.read_bytes()
            # A non-Boolean specification cannot be represented as a threshold.
            bad = subprocess.run([*cli, "fit", FIXTURES / "mean.wat", basis, "--out", result], capture_output=True)
            self.assertEqual(bad.returncode, 1)
            self.assertEqual(json.loads(bad.stdout)["status"], "no-threshold")
            self.assertEqual(result.read_bytes(), existing)

    def test_mean_and_single_pair_counterexample(self):
        ref = Program.load(FIXTURES / "mean.wat")
        self.assertEqual(check(ref, Program.load(FIXTURES / "mean32.wat"), monotonic()+10)["status"], "equivalent")
        witness = check(ref, Program.load(FIXTURES / "mean-rare.wat"), monotonic()+10)["witness"]
        self.assertEqual(witness, {"x": 0x12345678, "y": 0x9abcdef0, "reference": 1450744500, "candidate": 1450744501})
        self.assertEqual(check(ref, ref, monotonic()-1)["status"], "inconclusive")

    def test_symbolic_semantics_against_runtime(self):
        # Independent concrete evaluation also covers masked variable shifts,
        # zero-initialized locals, modular overflow and signed LEB immediates.
        programs = [Program.load(f) for f in FIXTURES.glob("*.wat")] + [
            module("local.get 0 local.get 1 i32.shr_u"),
            module("(local i64) local.get 0 i64.extend_i32_u i64.const -1 i64.add local.get 1 i64.extend_i32_u i64.shr_u i32.wrap_i64"),
            module("(local i32) local.get 2 local.get 0 i32.add"),
            module("local.get 1 local.get 0 i32.lt_u"),
        ]
        for n in (0, 0x7fffffff, 0x80000000, U32):
            programs.append(module("local.get 0").threshold(n))
        for program in programs:
            for x in (0, 1, 0x80000000, U32):
                for y in (0, 1, 31, 32, 63, 64, U32):
                    terms = [(X, z3.BitVecVal(x, 32)), (Y, z3.BitVecVal(y, 32))]
                    expected = z3.simplify(z3.substitute(program.term, *terms)).as_long()
                    self.assertEqual(program.run(x, y), expected)

    def test_reject_unsupported_valid_wasm(self):
        for wat in [
            '(module (memory 1) (func (export "apply") (param i32 i32) (result i32) i32.const 0))',
            '(module (func (export "apply") (param i32 i32) (result i32) local.get 0 local.get 1 i32.div_u))',
            '(module (func (export "apply") (param i32) (result i32) local.get 0))',
        ]:
            with self.subTest(wat=wat), self.assertRaises(ValueError):
                Program(wasm.wat2wasm(wat))

    def test_threshold_bounds_and_unrepresentable_boolean(self):
        identity = module("local.get 0")
        for t in (0, U32, 0x80000000):
            result, report = fit(identity.threshold(t), identity, monotonic()+15)
            self.assertEqual(report["threshold"], t)
            self.assertEqual(report["status"], "equivalent")
            self.assertIsNotNone(result)
        result, report = fit(module("local.get 0 i32.const 11 i32.eq"), identity, monotonic()+10)
        self.assertIsNone(result)
        self.assertEqual(report["status"], "no-threshold")
