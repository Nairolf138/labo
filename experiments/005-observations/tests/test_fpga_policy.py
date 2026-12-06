"""Test law inference and the synthesized guard without the optional HDL tools."""
import importlib.util
from itertools import product
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "examples/fpga_fifo/run.py"
SPEC = importlib.util.spec_from_file_location("fifo_experiment", PATH)
FIFO = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIFO)


class FifoPolicyTest(unittest.TestCase):
    def test_learns_conservation_without_names_or_signs(self):
        rows = [(6, 0, 0, 6), (0, 1, 0, 1), (12, 0, 1, 11), (8, 1, 1, 8)]
        self.assertEqual(FIFO.learn(rows), (0, 1, -1))
        swapped = [(before, pop, push, after) for before, push, pop, after in rows]
        self.assertEqual(FIFO.learn(swapped), (0, -1, 1))
        with self.assertRaisesRegex(ValueError, "unique"):
            FIFO.learn(rows[:1])

    def test_derived_guard_keeps_capacity_for_all_modeled_transitions(self):
        allowed, count = FIFO.policy((0, 1, -1), [4, 16])
        self.assertEqual(count, 2)
        self.assertEqual(allowed, (True, True, False, True))
        self.assertEqual(FIFO.refusal_expression(allowed), "(physically_full && !pop_i)")
        for depth in (4, 16):
            for level in range(depth + 1):
                for push, pop in product((False, True), repeat=2):
                    actual = level + (push and allowed[2 * (level == depth) + pop]) - (pop and level > 0)
                    self.assertLessEqual(actual, depth)
                    self.assertGreaterEqual(actual, 0)
