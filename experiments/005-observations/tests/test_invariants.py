"""Regression cases for discovery, local proof and reversible construction."""
from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "examples")]
from invariants import Law, Move, certify, complete_reversible, discover, refine_space
from lois import design_one_extra_action, observations, transfer_instrument


class InvariantTest(unittest.TestCase):
    def test_isolates_a_law_and_abstains_when_data_are_underdetermined(self):
        for seed in (137, 5, 9741):
            pairs = list(observations(seed))
            law, diagnostics = discover(pairs)
            self.assertEqual(diagnostics["candidateDimension"], 1)
            self.assertEqual(law.terms, ((0, 1),))
            linear, _ = discover(pairs, degree=1)
            self.assertIsNone(linear)
            ambiguous, details = discover(pairs[:1])
            self.assertIsNone(ambiguous)
            self.assertGreater(details["candidateDimension"], 1)

    def test_local_proof_matches_exhaustive_enumeration_with_wrapped_terms(self):
        law = Law(((0, 3), (0, 1)))
        cells = 3
        for move in [*transfer_instrument(cells), Move("bit_flip", (5,), (1, 0))]:
            exact = all(law.value(state, cells) == law.value(move.apply(state), cells)
                        for state in range(1 << (2 * cells)))
            self.assertEqual(certify(law, [move], cells)["status"] == "holds", exact)

    def test_clean_auxiliary_changes_which_reversible_operations_are_realizable(self):
        law = Law(((0, 1),))
        dirty_count = 0
        for table in permutations(range(4)):
            requested = Move("requested", (0, 1), table)
            dirty, report = complete_reversible(law, requested, 2, (2, 3))
            if dirty is None:
                self.assertGreater(report["sourceCount"], report["targetCount"])
            else:
                dirty_count += 1
            clean, _ = complete_reversible(law, requested, 2, (2, 3), initialized=0)
            self.assertEqual(len(set(clean.table)), 16)
            self.assertEqual(certify(law, [clean], 2)["status"], "holds")
            self.assertEqual(tuple(clean.apply(n) & 3 for n in range(4)), table)
        self.assertEqual(dirty_count, 6)

    def test_receiver_can_keep_a_combination_when_each_generator_fails(self):
        terms = ((0,), (1,))
        swap = Move("swap", (0, 1), (0, 2, 1, 3))
        still_valid, witnesses = refine_space(terms, [1, 2], iter([swap]), 3)
        self.assertEqual(still_valid, [3])
        self.assertEqual(len(witnesses), 1)
        self.assertEqual(certify(Law(terms), [swap], 3)["status"], "holds")

    def test_can_construct_a_new_action_without_breaking_an_invariant(self):
        law = Law(((0, 1),))
        result = design_one_extra_action(law, [])
        self.assertEqual(result["originalFunctions"], 1)
        self.assertEqual(result["functionsWithOneNewAction"], 2)
        added = Move("new", (0, 1, 2, 3), result["table"])
        self.assertEqual(certify(law, [added], 2)["status"], "holds")
        self.assertEqual(tuple(added.apply(state) & 3 for state in range(4)), result["newFunction"])

    def test_separate_receiver_consumes_frozen_artifact(self):
        command = [sys.executable, ROOT / "examples/lois.py"]
        with tempfile.TemporaryDirectory() as folder:
            artifact = Path(folder) / "loi.json"
            subprocess.check_output([*command, "--learn-only", "--out", folder], timeout=30)
            before = artifact.read_bytes()
            report = json.loads(subprocess.check_output([*command, "--use-law", artifact], timeout=30))
            self.assertNotIn("discovery", report)
            self.assertEqual(report["transfer"]["moves"], 8192)
            self.assertEqual(report["negative_control"]["status"], "violated")
            self.assertEqual(report["negative_control"]["randomViolations"], 0)
            self.assertEqual(report["routed_operation"]["withInitialization"], 24)
            self.assertEqual(report["routed_operation"]["longestShortestProgram"], 3)
            self.assertEqual(artifact.read_bytes(), before)
