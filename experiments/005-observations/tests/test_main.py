"""Regression cases for destructive observations and synthesized readouts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples")]
from main import Model, SearchLimit, check_obstruction, design_readout, fixed_sequence, synthesize
from bench import evaluate, latch_model, one_shot, unlock


class ObservationTest(unittest.TestCase):
    def test_adaptive_measurements_can_succeed_when_all_fixed_sequences_fail(self):
        report = evaluate("latch", latch_model())
        self.assertEqual((report["adaptive"], report["fixed"]), (2, "impossible"))
        self.assertEqual(report["worldsReplayed"], 8)
        report = evaluate("persistent", latch_model(destructive=False))
        self.assertEqual((report["adaptive"], report["fixed"]), (2, 3))

    def test_obstruction_when_every_pair_is_individually_distinguishable(self):
        model = Model(one_shot())
        for first in ("a", "b", "c"):
            for second in ("a", "b", "c"):
                if first != second:
                    self.assertNotEqual(model.actions[f"is_{first}"][1][first][0],
                                        model.actions[f"is_{first}"][1][second][0])
        report = synthesize(model)
        self.assertEqual(report["status"], "impossible")
        check_obstruction(model, report["obstruction"])
        report["obstruction"][0]["responses"]["is_a"] = ["0", 0]
        with self.assertRaisesRegex(ValueError, "invalid transition"):
            check_obstruction(model, report["obstruction"])

    def test_prepare_returns_no_information_and_changes_what_can_be_measured(self):
        model = Model(unlock())
        report = synthesize(model)
        self.assertEqual(report["worstCost"], 2)
        self.assertEqual(report["program"][0], {"measure": "prepare", "branches": {"ok": 1}})
        self.assertEqual(report["program"][1]["measure"], "read")
        self.assertEqual(fixed_sequence(model)["sequence"], ("prepare", "read"))
        self.assertEqual(evaluate("unlock", unlock())["worldsReplayed"], 2)

    def test_minimax_accounts_for_price(self):
        report = synthesize(Model(latch_model(mode_cost=5, backup_cost=4)))
        self.assertEqual(report["worstCost"], 4)
        self.assertEqual(report["program"][0]["measure"], "backup")
        with self.assertRaises(SearchLimit):
            synthesize(Model(latch_model()), limit=1)

    def test_synthesizes_the_equality_readout(self):
        model = Model(latch_model(goal="equality"))
        self.assertEqual(synthesize(model)["status"], "impossible")
        self.assertEqual(design_readout(model, ["left", "right"], 1)["status"], "no-readout")
        readout = design_readout(model, ["left", "right"], 2)
        self.assertEqual(readout["bits"], 1)
        self.assertEqual(readout["decoder"], [
            [("0", "0"), "1"], [("0", "1"), "0"], [("1", "0"), "0"], [("1", "1"), "1"],
        ])
        self.assertEqual(design_readout(model, ["mode", "left", "right"], 2)["channels"],
                         ("left", "right"))

    def test_reports_distinct_search_and_physical_limits_on_the_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "instrument.json"
            fixture.write_text(json.dumps(one_shot()))
            command = [sys.executable, ROOT / "src/main.py", fixture]
            report = json.loads(subprocess.check_output([*command, "--concurrent", "is_a", "is_b"]))
            self.assertEqual(report["status"], "impossible")
            self.assertEqual(report["readout"]["bits"], 2)
            limit = subprocess.run([*command, "--limit", "1"], capture_output=True)
            self.assertEqual(limit.returncode, 2)
            self.assertEqual(json.loads(limit.stdout)["status"], "inconclusive")
