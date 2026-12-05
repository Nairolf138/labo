"""Check binding between the approved plan, verified kernels and linked exports."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

import wasmtime as wasm

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "examples/u32"
sys.path.insert(0, str(ROOT / "src"))
from compose import compose, parse_plan
from make_certificate import prove
from wasm32 import WasmProgram


def kernel(body):
    return wasm.wat2wasm(f'(module (func (export "apply") (param i32 i32) (result i32) {body}))')


class ComposeTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.reference = self.folder / "reference"
        self.proposal = self.folder / "proposal"
        self.reference.mkdir()
        self.proposal.mkdir()
        self.plan = self.folder / "plan.json"
        self.output = self.folder / "output.wasm"

    def compile(self, pipelines):
        self.plan.write_text(json.dumps({"version": 1, "pipelines": pipelines}))
        return compose(self.plan, self.reference, self.proposal, self.output)

    def test_reuses_proof_by_binary_pair_and_keeps_old_release_on_error(self):
        reference, replacement = [WasmProgram.load(FIXTURES / f"{name}.wat") for name in ("mean", "mean32")]
        proof, _ = prove(reference, replacement, 20000)
        for name in ("average", "mean"):
            (self.reference / f"{name}.wasm").write_bytes(reference.binary)
            (self.proposal / f"{name}.wasm").write_bytes(replacement.binary)
        (self.proposal / "average.jsonl").write_bytes(proof)
        pipelines = {
            "smooth": {"inputs": 3, "steps": [["mean", 0, 1], ["average", 3, 2]], "result": 4},
            "blend": {"inputs": 2, "steps": [["average", 0, 1]], "result": 2},
        }
        report = self.compile(pipelines)
        self.assertEqual(report["proofsChecked"], 1)
        self.assertEqual(report["proofBytes"], len(proof))
        original = self.output.read_bytes()
        self.assertEqual(report["artifactSha256"], sha256(original).hexdigest())
        store = wasm.Store()
        exports = wasm.Instance(store, wasm.Module(store.engine, original), []).exports(store)
        self.assertEqual(exports["smooth"](store, 10, 4, 17), 12)
        self.assertEqual(exports["blend"](store, 10, 4), 7)

        # The same valid proof cannot be used to replace a different binary.
        rare = WasmProgram.load(FIXTURES / "mean-rare.wat")
        (self.proposal / "mean.wasm").write_bytes(rare.binary)
        (self.proposal / "mean.jsonl").write_bytes(proof)
        with self.assertRaisesRegex(ValueError, "does not match"):
            self.compile(pipelines)
        self.assertEqual(self.output.read_bytes(), original)

    def test_argument_order_high_locals_and_projection(self):
        subtract = kernel("local.get 0 local.get 1 i32.sub")
        for folder in (self.reference, self.proposal):
            (folder / "sub.wasm").write_bytes(subtract)
        steps = [["sub", 31, 0]] + [["sub", i + 31, 0] for i in range(1, 150)]
        report = self.compile({
            "chain": {"inputs": 32, "steps": steps, "result": 181},
            "previous": {"inputs": 32, "steps": steps, "result": 129},
            "projection": {"inputs": 1, "steps": [], "result": 0},
        })
        self.assertEqual(report["proofsChecked"], 0)
        store = wasm.Store()
        module = wasm.Module(store.engine, self.output.read_bytes())
        self.assertFalse(module.imports)
        exports = wasm.Instance(store, module, []).exports(store)
        args = [1] + [0] * 30 + [1000]
        self.assertEqual(exports["chain"](store, *args), 850)
        self.assertEqual(exports["previous"](store, *args), 902)
        self.assertEqual(exports["projection"](store, 17), 17)

    def test_rejects_forward_wiring_before_publish(self):
        reference_data = kernel("local.get 0")
        for folder in (self.reference, self.proposal):
            (folder / "x.wasm").write_bytes(reference_data)
        for steps in [[["x", 0, 2]], [["../x", 0, 1]], [["x", True, 1]]]:
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                self.compile({"filter": {"inputs": 2, "steps": steps, "result": 2}})
            self.assertFalse(self.output.exists())
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_plan(b'{"version":1,"version":1,"pipelines":{}}')

    def test_identical_kernel_must_still_belong_to_the_pure_subset(self):
        data = kernel("local.get 0 local.get 1 i32.div_u")
        for folder in (self.reference, self.proposal):
            (folder / "div.wasm").write_bytes(data)
        with self.assertRaisesRegex(ValueError, "unsupported Wasm opcode"):
            self.compile({"division": {"inputs": 2, "steps": [["div", 0, 1]], "result": 2}})
        self.assertFalse(self.output.exists())
