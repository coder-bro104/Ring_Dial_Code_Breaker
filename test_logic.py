"""
test_logic.py  –  Unit tests for Ring Dial Codebreaker (pure-logic layer).

Run:  python test_logic.py        (no external packages needed)
      python -m pytest test_logic.py -v   (if pytest is installed)
"""
import sys
import types
import unittest
import unittest.mock as mock

# ── Headless shim: stub out tkinter so we can import main.py ──────────────────
_tk_stub = types.ModuleType("tkinter")
_tk_stub.Canvas   = mock.MagicMock()
_tk_stub.Frame    = mock.MagicMock()
_tk_stub.Label    = mock.MagicMock()
_tk_stub.Button   = mock.MagicMock()
_tk_stub.Tk       = mock.MagicMock()
_tk_stub.Event    = mock.MagicMock()
_tk_stub.PIESLICE = "pieslice"
_tk_stub.ARC      = "arc"
sys.modules.setdefault("tkinter", _tk_stub)

# Import logic symbols directly from main
from main import (  # noqa: E402
    Segment,
    Move,
    RingPuzzle,
    Solver,
    LevelGenerator,
    build_levels,
)


# ── helpers ───────────────────────────────────────────────────────────────────
def make_puzzle(n_rings: int = 2, n_segs: int = 4) -> RingPuzzle:
    """Create a simple solved puzzle with n_rings rings, n_segs segments each."""
    colors = ["red", "blue", "green", "yellow", "purple", "orange"]
    segs = [
        [Segment(colors[(r + s) % len(colors)], "none") for s in range(n_segs)]
        for r in range(n_rings)
    ]
    return RingPuzzle(segs, [0] * n_rings)


# ═════════════════════════════════════════════════════════════════════════════
class TestSegment(unittest.TestCase):
    def test_default_symbol(self):
        s = Segment("red")
        self.assertEqual(s.symbol, "none")

    def test_custom_symbol(self):
        s = Segment("blue", "star")
        self.assertEqual(s.color, "blue")
        self.assertEqual(s.symbol, "star")


# ═════════════════════════════════════════════════════════════════════════════
class TestRotationWrapAround(unittest.TestCase):
    """Offset must wrap modulo n_segs."""

    def test_rotate_cw_wraps(self):
        p = make_puzzle(n_rings=1, n_segs=4)
        p.rotate(0, 4)  # full rotation
        self.assertEqual(p.offsets[0], 0)

    def test_rotate_ccw_wraps(self):
        p = make_puzzle(n_rings=1, n_segs=6)
        p.rotate(0, -1)
        self.assertEqual(p.offsets[0], 5)  # -1 mod 6 == 5

    def test_multi_step_wrap(self):
        p = make_puzzle(n_rings=1, n_segs=8)
        p.rotate(0, 10)  # 10 mod 8 == 2
        self.assertEqual(p.offsets[0], 2)

    def test_large_negative_wrap(self):
        p = make_puzzle(n_rings=1, n_segs=6)
        p.rotate(0, -7)  # -7 mod 6 == 5
        self.assertEqual(p.offsets[0], 5)

    def test_multiple_rings_independent(self):
        p = make_puzzle(n_rings=3, n_segs=6)
        p.rotate(0, 2)
        p.rotate(1, 5)
        p.rotate(2, -1)
        self.assertEqual(p.offsets[0], 2)
        self.assertEqual(p.offsets[1], 5)
        self.assertEqual(p.offsets[2], 5)  # -1 mod 6


# ═════════════════════════════════════════════════════════════════════════════
class TestWinDetection(unittest.TestCase):
    """is_solved() and is_match() correctness."""

    def test_fresh_puzzle_is_solved(self):
        p = make_puzzle()
        self.assertTrue(p.is_solved())

    def test_rotation_breaks_solved(self):
        p = make_puzzle(n_rings=2, n_segs=4)
        p.rotate(0, 1)
        self.assertFalse(p.is_solved())

    def test_full_rotation_restores_solved(self):
        p = make_puzzle(n_rings=1, n_segs=6)
        p.rotate(0, 6)
        self.assertTrue(p.is_solved())

    def test_partial_match(self):
        p = make_puzzle(n_rings=3, n_segs=4)
        p.rotate(0, 1)  # ring 0 broken
        # rings 1, 2 still at offset 0 -> matched
        self.assertTrue(p.is_match(1))
        self.assertTrue(p.is_match(2))
        self.assertFalse(p.is_match(0))
        self.assertFalse(p.is_solved())

    def test_at_lock_returns_correct_segment(self):
        # Build a 1-ring, 4-seg puzzle with known colors
        segs = [[Segment("red"), Segment("blue"), Segment("green"), Segment("yellow")]]
        p = RingPuzzle(segs, [0])
        self.assertEqual(p.at_lock(0).color, "red")
        p.rotate(0, 1)
        self.assertEqual(p.at_lock(0).color, "yellow")   # shifted backwards


# ═════════════════════════════════════════════════════════════════════════════
class TestUndo(unittest.TestCase):
    def test_undo_single_move(self):
        p = make_puzzle(n_rings=2, n_segs=4)
        move = p.rotate(0, 2)
        p.undo_move(move)
        self.assertEqual(p.offsets[0], 0)
        self.assertTrue(p.is_solved())

    def test_undo_multiple_moves(self):
        p = make_puzzle(n_rings=2, n_segs=6)
        m1 = p.rotate(0, 3)
        m2 = p.rotate(1, 2)
        p.undo_move(m2)
        self.assertEqual(p.offsets[1], 0)
        p.undo_move(m1)
        self.assertEqual(p.offsets[0], 0)
        self.assertTrue(p.is_solved())

    def test_undo_ccw_move(self):
        p = make_puzzle(n_rings=1, n_segs=6)
        move = p.rotate(0, -2)
        p.undo_move(move)
        self.assertEqual(p.offsets[0], 0)


# ═════════════════════════════════════════════════════════════════════════════
class TestLinkedRings(unittest.TestCase):
    """Rotating a trigger ring must also move the driven ring."""

    def _linked_puzzle(self, mult: int = 1) -> RingPuzzle:
        segs = [
            [Segment(c) for c in ["red", "blue", "green", "yellow"]],
            [Segment(c) for c in ["purple", "orange", "teal", "pink"]],
        ]
        return RingPuzzle(segs, [0, 0], link_rules=[(0, 1, mult)])

    def test_linked_same_direction(self):
        p = self._linked_puzzle(mult=1)
        p.rotate(0, 2)
        self.assertEqual(p.offsets[0], 2)
        self.assertEqual(p.offsets[1], 2)

    def test_linked_opposite_direction(self):
        p = self._linked_puzzle(mult=-1)
        p.rotate(0, 1)
        self.assertEqual(p.offsets[0], 1)
        self.assertEqual(p.offsets[1], 3)  # -1 mod 4 == 3

    def test_non_trigger_ring_unaffected(self):
        """Rotating the driven ring directly should NOT trigger the link."""
        p = self._linked_puzzle(mult=1)
        p.rotate(1, 2)  # ring 1 is driven, not trigger
        self.assertEqual(p.offsets[0], 0)
        self.assertEqual(p.offsets[1], 2)

    def test_undo_linked_move(self):
        p = self._linked_puzzle(mult=1)
        move = p.rotate(0, 2)
        p.undo_move(move)
        self.assertEqual(p.offsets[0], 0)
        self.assertEqual(p.offsets[1], 0)
        self.assertTrue(p.is_solved())


# ═════════════════════════════════════════════════════════════════════════════
class TestSolver(unittest.TestCase):
    def test_already_solved(self):
        p = make_puzzle(n_rings=2, n_segs=4)
        sol = Solver().solve(p)
        self.assertEqual(sol, [])

    def test_single_ring_solution(self):
        p = make_puzzle(n_rings=1, n_segs=4)
        p.rotate(0, 3)          # scramble
        sol = Solver().solve(p)
        # Apply solution
        for r, s in sol:
            p.rotate(r, s)
        self.assertTrue(p.is_solved())

    def test_multi_ring_solution(self):
        p = make_puzzle(n_rings=3, n_segs=6)
        p.rotate(0, 2)
        p.rotate(1, 4)
        p.rotate(2, 1)
        sol = Solver().solve(p)
        for r, s in sol:
            p.rotate(r, s)
        self.assertTrue(p.is_solved())

    def test_solution_is_minimal_or_valid(self):
        """Any solution from the solver must actually solve the puzzle."""
        import random
        rng = random.Random(42)
        p = make_puzzle(n_rings=2, n_segs=4)
        for _ in range(6):
            p.rotate(rng.randrange(2), rng.choice([-1, 1]))
        sol = Solver().solve(p)
        for r, s in sol:
            p.rotate(r, s)
        self.assertTrue(p.is_solved())


# ═════════════════════════════════════════════════════════════════════════════
class TestGenerator(unittest.TestCase):
    """LevelGenerator must always produce solvable puzzles."""

    def _assert_solvable(self, puzzle: RingPuzzle, label: str) -> None:
        sol = Solver().solve(puzzle)
        test = puzzle.clone()
        for r, s in sol:
            test.rotate(r, s)
        self.assertTrue(test.is_solved(), f"{label}: solution does not solve puzzle")

    def test_simple_3ring(self):
        p = LevelGenerator.generate(3, 6, 0, scramble=10, seed=999)
        self._assert_solvable(p, "3-ring 6-seg")

    def test_4ring_with_symbols(self):
        p = LevelGenerator.generate(4, 6, 2, scramble=15, seed=1234)
        self._assert_solvable(p, "4-ring 6-seg symbols")

    def test_5ring(self):
        p = LevelGenerator.generate(5, 8, 4, scramble=25, seed=5678)
        self._assert_solvable(p, "5-ring 8-seg")

    def test_with_link_rules(self):
        p = LevelGenerator.generate(4, 8, 2, [(0, 1, 1)], scramble=20, seed=9999)
        self._assert_solvable(p, "4-ring linked")

    def test_all_8_builtin_levels(self):
        levels = build_levels()
        self.assertEqual(len(levels), 8)
        for i, lv in enumerate(levels):
            self._assert_solvable(lv, f"Level {i+1}")

    def test_different_seeds_give_different_puzzles(self):
        p1 = LevelGenerator.generate(3, 6, 0, seed=1)
        p2 = LevelGenerator.generate(3, 6, 0, seed=2)
        # At least one ring offset should differ after scrambling
        # (extremely unlikely to be identical)
        self.assertNotEqual(p1.offsets, p2.offsets)

    def test_zero_scramble_is_already_solved(self):
        p = LevelGenerator.generate(2, 4, 0, scramble=0, seed=42)
        self.assertTrue(p.is_solved())


# ═════════════════════════════════════════════════════════════════════════════
class TestClone(unittest.TestCase):
    def test_clone_is_independent(self):
        p  = make_puzzle(n_rings=2, n_segs=4)
        p2 = p.clone()
        p.rotate(0, 2)
        self.assertEqual(p2.offsets[0], 0, "clone should be unaffected")

    def test_clone_copies_state(self):
        p = make_puzzle(n_rings=2, n_segs=4)
        p.rotate(0, 3)
        p2 = p.clone()
        self.assertEqual(p2.offsets, p.offsets)


# ═════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    unittest.main(verbosity=2)
