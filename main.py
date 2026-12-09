"""
Ring Dial Codebreaker
=====================
A polished single-window puzzle game using Python 3 + tkinter only.

Run:   python main.py

Controls:
  Mouse  – click a ring to select it; drag to rotate; scroll wheel to nudge
  < / >  – buttons on the right panel rotate the selected ring
  ←/→    – rotate selected ring one step CW/CCW
  ↑/↓    – cycle through rings
  Z      – undo last move
  R      – reset level
"""
from __future__ import annotations

import math
import random
import time
import tkinter as tk
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

# ─────────────────────────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────────────────────────
CANVAS_W, CANVAS_H = 700, 700
CENTER_X, CENTER_Y = CANVAS_W // 2, CANVAS_H // 2

RING_INNER_R    = 72     # inner radius of the first (innermost) ring
RING_WIDTH      = 54     # radial thickness of every ring
RING_GAP        = 7      # gap between consecutive rings

ANIM_DURATION_MS = 210   # rotation animation duration (ms)
ANIM_FPS         = 60    # animation frame rate

# Color-blind-friendly segment fill palette (color-name → hex)
SEGMENT_COLORS = {
    "red":    "#E05252",
    "blue":   "#4A90D9",
    "green":  "#5CB85C",
    "yellow": "#F0C040",
    "purple": "#9B59B6",
    "orange": "#E67E22",
    "teal":   "#1ABC9C",
    "pink":   "#E91E8C",
}
COLOR_NAMES = list(SEGMENT_COLORS.keys())
COLOR_HEX   = list(SEGMENT_COLORS.values())

# Available symbols (index 0 = no symbol)
SYMBOL_NAMES = ["none", "circle", "triangle", "square", "star"]
STAR_POINTS  = 5

# Theme colours
BG_COLOR        = "#1A1A2E"
RING_STROKE     = "#3A3A5C"
RING_STROKE_SEL = "#A0C4FF"
LOCK_LINE_COLOR = "#FFD700"
MATCH_GLOW      = "#00FF88"

HUD_BG  = "#16213E"
HUD_FG  = "#E0E0FF"
BTN_BG  = "#0F3460"
BTN_FG  = "#E0E0FF"
BTN_ABG = "#E94560"
BTN_AFG = "#FFFFFF"

FONT_TITLE  = ("Consolas", 18, "bold")
FONT_NORMAL = ("Consolas", 12)
FONT_SMALL  = ("Consolas", 10)
FONT_LARGE  = ("Consolas", 26, "bold")

MAX_HINTS = 3
MAX_UNDO  = 50


# ─────────────────────────────────────────────────────────────────
# DATA STRUCTURES
# ─────────────────────────────────────────────────────────────────
@dataclass
class Segment:
    """One slice in a ring: a color plus an optional symbol."""
    color:  str          # key in SEGMENT_COLORS
    symbol: str = "none" # one of SYMBOL_NAMES


@dataclass
class Move:
    """One rotation action, kept on the undo stack."""
    ring_idx:     int
    steps:        int                           # positive = CW, negative = CCW
    linked_moves: list[tuple[int, int]] = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────
# RING PUZZLE  (pure logic, no UI)
# ─────────────────────────────────────────────────────────────────
class RingPuzzle:
    """
    Puzzle state.

    offset[i] means ring i has been rotated *clockwise* by offset[i] steps
    from its initial layout.  The segment sitting at the lock line for
    ring i is:
        segments[i][(target[i] - offset[i]) % n_segs[i]]

    The solved state is offset[i] == 0 for all i (generator ensures this).
    """

    def __init__(
        self,
        segments:   list[list[Segment]],
        target:     list[int],
        link_rules: list[tuple[int, int, int]] | None = None,
    ) -> None:
        """
        Parameters
        ----------
        segments   : [ring_idx][seg_idx] -> Segment
        target     : target[ring_idx] = segment index that must sit at lock line
        link_rules : (trigger_ring, driven_ring, multiplier) – when trigger
                     rotates +1 step, driven rotates +multiplier steps
        """
        self.segments   = segments
        self.n_rings    = len(segments)
        self.n_segs     = [len(s) for s in segments]
        self.target     = list(target)
        self.offsets    = [0] * self.n_rings
        self.link_rules: list[tuple[int, int, int]] = link_rules or []

    # ── accessors ────────────────────────────────────────────────
    def at_lock(self, ring: int) -> Segment:
        """Return the segment currently visible at the lock line for *ring*."""
        n   = self.n_segs[ring]
        idx = (self.target[ring] - self.offsets[ring]) % n
        return self.segments[ring][idx]

    def is_match(self, ring: int) -> bool:
        """True when the lock-line segment for *ring* equals the target."""
        seg = self.at_lock(ring)
        tgt = self.segments[ring][self.target[ring]]
        return seg.color == tgt.color and seg.symbol == tgt.symbol

    def is_solved(self) -> bool:
        return all(self.is_match(r) for r in range(self.n_rings))

    # ── mutation ─────────────────────────────────────────────────
    def rotate(self, ring: int, steps: int) -> Move:
        """
        Rotate *ring* by *steps* (positive = CW) and propagate link rules.
        Returns the Move for the undo stack.
        """
        n = self.n_segs[ring]
        self.offsets[ring] = (self.offsets[ring] + steps) % n
        linked: list[tuple[int, int]] = []
        for (trig, driven, mult) in self.link_rules:
            if trig == ring:
                ds = (steps * mult) % self.n_segs[driven]
                self.offsets[driven] = (self.offsets[driven] + ds) % self.n_segs[driven]
                linked.append((driven, ds))
        return Move(ring, steps % n, linked)

    def undo_move(self, move: Move) -> None:
        """Reverse a previously applied Move."""
        n = self.n_segs[move.ring_idx]
        self.offsets[move.ring_idx] = (self.offsets[move.ring_idx] - move.steps) % n
        for (driven, ds) in move.linked_moves:
            self.offsets[driven] = (self.offsets[driven] - ds) % self.n_segs[driven]

    # ── state helpers ────────────────────────────────────────────
    def clone(self) -> "RingPuzzle":
        """Return an independent copy (segments array shared, offsets copied)."""
        p            = RingPuzzle.__new__(RingPuzzle)
        p.segments   = self.segments   # immutable contents – safe to share
        p.n_rings    = self.n_rings
        p.n_segs     = list(self.n_segs)
        p.target     = list(self.target)
        p.offsets    = list(self.offsets)
        p.link_rules = list(self.link_rules)
        return p

    def state(self) -> tuple[int, ...]:
        return tuple(self.offsets)

    def set_state(self, state: tuple[int, ...]) -> None:
        self.offsets = list(state)


# ─────────────────────────────────────────────────────────────────
# BFS SOLVER
# ─────────────────────────────────────────────────────────────────
class Solver:
    """
    BFS over the offset-space.  Returns the shortest sequence of
    (ring_idx, steps) moves that solves the puzzle, or [] if already solved.

    Falls back to a greedy ring-by-ring approach when the state space is
    too large for BFS (> 5 000 states).
    """

    def solve(self, puzzle: RingPuzzle) -> list[tuple[int, int]]:
        if puzzle.is_solved():
            return []

        p = puzzle.clone()

        # State-space size guard
        if math.prod(p.n_segs) > 5_000:
            return self._greedy(puzzle)

        start = p.state()
        # parent_map: state -> (parent_state | None, ring, steps)
        parent_map: dict[tuple, tuple] = {start: (None, -1, 0)}
        queue: deque[tuple[int, ...]] = deque([start])

        while queue:
            state = queue.popleft()
            p.set_state(state)
            if p.is_solved():
                return self._reconstruct(parent_map, state)
            for ring in range(p.n_rings):
                for steps in (1, -1):
                    p2 = p.clone()
                    p2.rotate(ring, steps)
                    ns = p2.state()
                    if ns not in parent_map:
                        parent_map[ns] = (state, ring, steps)
                        queue.append(ns)
        return []

    @staticmethod
    def _reconstruct(parent_map: dict, goal: tuple) -> list[tuple[int, int]]:
        path: list[tuple[int, int]] = []
        state = goal
        while True:
            parent, ring, steps = parent_map[state]
            if parent is None:
                break
            path.append((ring, steps))
            state = parent
        path.reverse()
        return path

    @staticmethod
    def _greedy(puzzle: RingPuzzle) -> list[tuple[int, int]]:
        """Ring-by-ring greedy: rotate each ring until its lock matches."""
        p = puzzle.clone()
        moves: list[tuple[int, int]] = []
        for r in range(p.n_rings):
            for _ in range(p.n_segs[r]):
                if p.is_match(r):
                    break
                p.rotate(r, 1)
                moves.append((r, 1))
        return moves


# ─────────────────────────────────────────────────────────────────
# LEVEL GENERATOR
# ─────────────────────────────────────────────────────────────────
class LevelGenerator:
    """
    Generates solvable puzzles deterministically.

    Strategy
    --------
    1. Assign random colors/symbols to every segment.
    2. Fix target[r] = 0 for every ring → solved state = all offsets 0.
    3. Scramble by applying *scramble* random legal moves.

    The generator guarantees solvability because we start from a known-
    solved state and only apply valid moves (which are always reversible).
    """

    _rng = random.Random()

    @classmethod
    def generate(
        cls,
        n_rings:    int,
        n_segs:     int,
        n_symbols:  int,                          # 0 = colors only
        link_rules: list[tuple[int,int,int]] | None = None,
        scramble:   int = 20,
        seed:       int | None = None,
    ) -> RingPuzzle:
        if seed is not None:
            cls._rng.seed(seed)

        # Build segment arrays
        avail_symbols = SYMBOL_NAMES[: n_symbols + 1]   # includes "none"
        segments: list[list[Segment]] = []
        for r in range(n_rings):
            ring_segs = [
                Segment(
                    cls._rng.choice(COLOR_NAMES),
                    cls._rng.choice(avail_symbols),
                )
                for _ in range(n_segs)
            ]
            segments.append(ring_segs)

        target = [0] * n_rings
        puzzle = RingPuzzle(segments, target, link_rules)

        # Scramble from solved state
        for _ in range(scramble):
            r = cls._rng.randrange(n_rings)
            s = cls._rng.choice([-1, 1])
            puzzle.rotate(r, s)

        return puzzle


# ─────────────────────────────────────────────────────────────────
# LEVEL DEFINITIONS  (8 levels of increasing difficulty)
# ─────────────────────────────────────────────────────────────────
def build_levels() -> list[RingPuzzle]:
    G = LevelGenerator
    return [
        # 1 – Intro: 3 rings, 6 segments, colors only
        G.generate(3, 6, 0, scramble=8,  seed=101),
        # 2 – 3 rings, 6 segments, + circle symbol
        G.generate(3, 6, 1, scramble=12, seed=202),
        # 3 – 4 rings, 6 segments, circles + triangles
        G.generate(4, 6, 2, scramble=16, seed=303),
        # 4 – 4 rings, 8 segments, 3 symbol types
        G.generate(4, 8, 3, scramble=20, seed=404),
        # 5 – 5 rings, 6 segments, all symbols
        G.generate(5, 6, 4, scramble=24, seed=505),
        # 6 – 4 rings, 8 segments + 1 link rule
        G.generate(4, 8, 3, [(0, 1, 1)],          scramble=24, seed=606),
        # 7 – 5 rings, 8 segments + 2 link rules
        G.generate(5, 8, 4, [(0, 1, 1), (2, 3, -1)], scramble=30, seed=707),
        # 8 – 5 rings, 8 segments + 3 link rules (hardest)
        G.generate(5, 8, 4, [(0,1,1),(1,2,-1),(3,4,1)], scramble=40, seed=808),
    ]


# ─────────────────────────────────────────────────────────────────
# DRAWING UTILITIES
# ─────────────────────────────────────────────────────────────────
def _polar(cx: float, cy: float, r: float, deg: float) -> tuple[float, float]:
    """Convert polar coords to Cartesian (0 deg = right, CCW positive)."""
    rad = math.radians(deg)
    return cx + r * math.cos(rad), cy - r * math.sin(rad)


def _lighten(hex_color: str, factor: float = 0.30) -> str:
    """Return a brightened version of *hex_color* (for match-glow effect)."""
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r = min(255, int(r + (255 - r) * factor))
    g = min(255, int(g + (255 - g) * factor))
    b = min(255, int(b + (255 - b) * factor))
    return f"#{r:02X}{g:02X}{b:02X}"


def _draw_symbol(
    canvas: tk.Canvas,
    cx: float, cy: float, r: float,
    symbol: str, seg_color: str, tag: str,
) -> None:
    """Draw a small symbol at (cx, cy) with radius r."""
    if symbol == "none":
        return
    fill    = "#FFFFFF"
    outline = seg_color
    ow      = 1

    if symbol == "circle":
        canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                           fill=fill, outline=outline, width=ow, tags=tag)

    elif symbol == "triangle":
        pts = []
        for i in range(3):
            pts += list(_polar(cx, cy, r, 90 + i * 120))
        canvas.create_polygon(pts, fill=fill, outline=outline, width=ow, tags=tag)

    elif symbol == "square":
        canvas.create_rectangle(cx - r, cy - r, cx + r, cy + r,
                                 fill=fill, outline=outline, width=ow, tags=tag)

    elif symbol == "star":
        pts = []
        for i in range(STAR_POINTS * 2):
            ri    = r if i % 2 == 0 else r * 0.45
            angle = 90 + i * (360 / (STAR_POINTS * 2))
            pts += list(_polar(cx, cy, ri, angle))
        canvas.create_polygon(pts, fill=fill, outline=outline, width=ow, tags=tag)


# ─────────────────────────────────────────────────────────────────
# RING VIEW  (canvas drawing + per-ring smooth animation)
# ─────────────────────────────────────────────────────────────────
class RingView:
    """
    Renders all rings onto a tk.Canvas.
    Each ring can be animated independently via start_rotation_anim().
    """

    def __init__(self, canvas: tk.Canvas, puzzle: RingPuzzle) -> None:
        self.canvas        = canvas
        self.puzzle        = puzzle
        self._anim:        dict[int, dict] = {}
        self._extra_angle: list[float]     = [0.0] * puzzle.n_rings

    def set_puzzle(self, puzzle: RingPuzzle) -> None:
        self.puzzle        = puzzle
        self._anim         = {}
        self._extra_angle  = [0.0] * puzzle.n_rings

    # ── geometry ─────────────────────────────────────────────────
    def ring_bounds(self, ring: int) -> tuple[float, float, float]:
        """Return (inner_r, outer_r, mid_r) for *ring*."""
        inner = RING_INNER_R + ring * (RING_WIDTH + RING_GAP)
        outer = inner + RING_WIDTH
        return inner, outer, (inner + outer) * 0.5

    def _seg_start(self, ring: int, seg: int) -> float:
        """Start angle (degrees, tkinter convention) for segment *seg*."""
        n    = self.puzzle.n_segs[ring]
        step = 360.0 / n
        return (90.0 + step * (seg - self.puzzle.offsets[ring])
                + self._extra_angle[ring]) % 360.0

    # ── full redraw ───────────────────────────────────────────────
    def draw(
        self,
        selected_ring: int = -1,
        match_flags:   list[bool] | None = None,
    ) -> None:
        """Delete all ring canvas items and redraw from scratch."""
        self.canvas.delete("ring")
        for r in range(self.puzzle.n_rings):
            self._draw_ring(
                r,
                selected=(r == selected_ring),
                matched=(match_flags[r] if match_flags else False),
            )

    def _draw_ring(self, ring: int, selected: bool, matched: bool) -> None:
        n      = self.puzzle.n_segs[ring]
        step   = 360.0 / n
        inner, outer, mid = self.ring_bounds(ring)
        c      = self.canvas
        tag    = f"ring_r{ring}"
        stroke = RING_STROKE_SEL if selected else RING_STROKE
        swidth = 2 if selected else 1

        lock_seg_idx = (self.puzzle.target[ring] - self.puzzle.offsets[ring]) % n

        for s in range(n):
            seg    = self.puzzle.segments[ring][s]
            start  = self._seg_start(ring, s)
            extent = step - 1.8      # thin inter-segment gap
            fill   = SEGMENT_COLORS[seg.color]
            is_lock_seg = (s == lock_seg_idx)

            if matched and is_lock_seg:
                # Glow halo around the matched segment
                c.create_arc(
                    CENTER_X - outer - 5, CENTER_Y - outer - 5,
                    CENTER_X + outer + 5, CENTER_Y + outer + 5,
                    start=start, extent=extent,
                    style=tk.PIESLICE, fill="", outline=MATCH_GLOW, width=3,
                    tags=(tag, "ring"),
                )
                fill = _lighten(fill, 0.35)

            # Outer pieslice
            c.create_arc(
                CENTER_X - outer, CENTER_Y - outer,
                CENTER_X + outer, CENTER_Y + outer,
                start=start, extent=extent,
                style=tk.PIESLICE, fill=fill, outline=stroke, width=swidth,
                tags=(tag, "ring"),
            )
            # Inner cutout (gives the ring / donut shape)
            c.create_arc(
                CENTER_X - inner, CENTER_Y - inner,
                CENTER_X + inner, CENTER_Y + inner,
                start=start, extent=extent,
                style=tk.PIESLICE, fill=BG_COLOR, outline=stroke, width=swidth,
                tags=(tag, "ring"),
            )

            # Symbol at segment midpoint
            angle_mid = math.radians(start + extent * 0.5)
            sx = CENTER_X + mid * math.cos(angle_mid)
            sy = CENTER_Y - mid * math.sin(angle_mid)
            sym_r = min(RING_WIDTH * 0.5, 13.0)
            _draw_symbol(c, sx, sy, sym_r, seg.symbol,
                         SEGMENT_COLORS[seg.color], (tag, "ring"))

        # Ring label to the left
        lx, ly = _polar(CENTER_X, CENTER_Y, outer + 14, 180)
        c.create_text(
            lx, ly, text=f"R{ring + 1}",
            fill=RING_STROKE_SEL if selected else HUD_FG,
            font=FONT_SMALL, tags=(tag, "ring"),
        )

    def update_ring(self, ring: int, selected: bool, matched: bool) -> None:
        """Redraw one ring only (used during animation ticks)."""
        self.canvas.delete(f"ring_r{ring}")
        self._draw_ring(ring, selected, matched)

    # ── animation ────────────────────────────────────────────────
    def start_rotation_anim(
        self,
        ring:        int,
        steps:       int,
        on_complete: callable,
        selected:    bool,
        match_flags: list[bool],
    ) -> None:
        """Kick off an ease-in-out rotation animation for *ring*."""
        deg_per_step = 360.0 / self.puzzle.n_segs[ring]
        self._extra_angle[ring] = 0.0
        self._anim[ring] = {
            "t0":         time.monotonic(),
            "target_deg": steps * deg_per_step,
            "duration":   ANIM_DURATION_MS / 1000.0,
            "on_complete": on_complete,
            "selected":   selected,
            "match_flags": match_flags,
        }
        self._tick(ring)

    def _tick(self, ring: int) -> None:
        if ring not in self._anim:
            return
        a       = self._anim[ring]
        elapsed = time.monotonic() - a["t0"]
        t       = min(elapsed / a["duration"], 1.0)
        # Cubic ease-in-out
        ease    = t * t * (3.0 - 2.0 * t)
        self._extra_angle[ring] = a["target_deg"] * ease

        self.update_ring(ring, a["selected"], a["match_flags"][ring])

        if t < 1.0:
            delay = max(1, int(1000 / ANIM_FPS))
            self.canvas.after(delay, lambda: self._tick(ring))
        else:
            self._extra_angle[ring] = 0.0
            del self._anim[ring]
            a["on_complete"]()


# ─────────────────────────────────────────────────────────────────
# LOCK ICON  (drawn from canvas shapes, no images needed)
# ─────────────────────────────────────────────────────────────────
class LockIcon:
    _STATES = {
        "locked":  "#E05252",
        "partial": "#F0A040",
        "open":    "#5CB85C",
    }

    def __init__(self, canvas: tk.Canvas) -> None:
        self.canvas = canvas
        self._ids: list[int] = []

    def draw(self, state: str) -> None:
        for i in self._ids:
            self.canvas.delete(i)
        self._ids = []
        color = self._STATES.get(state, "#E05252")
        c  = self.canvas
        cx, cy = CENTER_X, CENTER_Y
        bw, bh = 26, 22

        # Lock body
        self._ids.append(c.create_rectangle(
            cx - bw, cy, cx + bw, cy + bh,
            fill=color, outline="#666", width=1, tags="lock",
        ))
        # Shackle
        if state == "open":
            self._ids.append(c.create_line(
                cx - bw + 4, cy - 2,
                cx - bw + 4, cy - 16,
                cx,          cy - 16,
                fill=color, width=5, tags="lock",
            ))
        else:
            self._ids.append(c.create_arc(
                cx - bw + 4, cy - 28,
                cx + bw - 4, cy + 2,
                start=0, extent=180,
                style=tk.ARC, outline=color, width=5, tags="lock",
            ))
        # Keyhole body
        kr = 5
        self._ids.append(c.create_oval(
            cx - kr, cy + 4, cx + kr, cy + 4 + kr * 2,
            fill=BG_COLOR, outline="", tags="lock",
        ))
        # Keyhole stem
        self._ids.append(c.create_polygon(
            cx - 3, cy + 4 + kr,
            cx + 3, cy + 4 + kr,
            cx,     cy + bh - 3,
            fill=BG_COLOR, outline="", tags="lock",
        ))
        # Status LED
        self._ids.append(c.create_oval(
            cx - 5, cy - 38, cx + 5, cy - 28,
            fill=color, outline="", tags="lock",
        ))


# ─────────────────────────────────────────────────────────────────
# LOCK LINE  (fixed reference marker drawn on the main canvas)
# ─────────────────────────────────────────────────────────────────
def draw_lock_line(canvas: tk.Canvas, n_rings: int) -> None:
    canvas.delete("lockline")
    outer_r = RING_INNER_R + n_rings * (RING_WIDTH + RING_GAP)
    # Dashed vertical line
    canvas.create_line(
        CENTER_X, CENTER_Y - RING_INNER_R + 4,
        CENTER_X, CENTER_Y - outer_r - 14,
        fill=LOCK_LINE_COLOR, width=2, dash=(4, 3), tags="lockline",
    )
    # Arrow tip
    canvas.create_polygon(
        CENTER_X - 8, CENTER_Y - outer_r - 10,
        CENTER_X + 8, CENTER_Y - outer_r - 10,
        CENTER_X,     CENTER_Y - outer_r - 24,
        fill=LOCK_LINE_COLOR, outline="", tags="lockline",
    )
    # Label
    canvas.create_text(
        CENTER_X, CENTER_Y - outer_r - 32,
        text="LOCK LINE",
        fill=LOCK_LINE_COLOR, font=FONT_SMALL, tags="lockline",
    )


# ─────────────────────────────────────────────────────────────────
# TARGET CARD  (side panel showing required pattern)
# ─────────────────────────────────────────────────────────────────
class TargetCard(tk.Frame):
    """
    Small panel that shows the required (color, symbol) for every ring.
    A green tick and glow indicate a matched ring.
    """

    _SEG_W, _SEG_H = 42, 30
    _PADDING = 6

    def __init__(self, parent: tk.Widget, puzzle: RingPuzzle) -> None:
        super().__init__(parent, bg=HUD_BG, bd=2, relief="groove",
                         padx=8, pady=8)
        self.puzzle = puzzle
        tk.Label(self, text="TARGET PATTERN",
                 font=FONT_SMALL, bg=HUD_BG, fg=LOCK_LINE_COLOR).pack()
        h = puzzle.n_rings * (self._SEG_H + self._PADDING) + self._PADDING
        self._cv = tk.Canvas(self, width=160, height=h,
                             bg=HUD_BG, highlightthickness=0)
        self._cv.pack(pady=(4, 0))

    def set_puzzle(self, puzzle: RingPuzzle) -> None:
        self.puzzle = puzzle
        h = puzzle.n_rings * (self._SEG_H + self._PADDING) + self._PADDING
        self._cv.config(height=h)
        self.redraw()

    def redraw(self, match_flags: list[bool] | None = None) -> None:
        cv   = self._cv
        cv.delete("all")
        p    = self.puzzle
        ph   = self._SEG_H
        pw   = self._SEG_W
        pad  = self._PADDING
        for r in range(p.n_rings):
            seg  = p.segments[r][p.target[r]]
            fill = SEGMENT_COLORS[seg.color]
            y    = pad + r * (ph + pad)
            matched = match_flags[r] if match_flags else False
            outline = MATCH_GLOW if matched else "#555"
            lw      = 2 if matched else 1
            # Color swatch
            cv.create_rectangle(pad, y, pad + pw, y + ph,
                                 fill=fill, outline=outline, width=lw)
            # Symbol inside swatch
            _draw_symbol(cv,
                         pad + pw * 0.5, y + ph * 0.5,
                         ph * 0.32, seg.symbol, fill, "target")
            # Ring label
            cv.create_text(pad + pw + 8, y + ph * 0.5,
                           text=f"Ring {r + 1}", fill=HUD_FG,
                           font=FONT_SMALL, anchor="w")
            # Tick mark
            if matched:
                cv.create_text(148, y + ph * 0.5,
                                text="✓", fill=MATCH_GLOW,
                                font=FONT_NORMAL)


# ─────────────────────────────────────────────────────────────────
# CONFETTI  (win animation)
# ─────────────────────────────────────────────────────────────────
class Confetti:
    def __init__(self, canvas: tk.Canvas) -> None:
        self.canvas   = canvas
        self._pieces: list[dict] = []
        self._running = False

    def start(self) -> None:
        self.canvas.delete("confetti")
        self._pieces  = []
        self._running = True
        rng = random.Random()
        for _ in range(90):
            x  = rng.uniform(60, CANVAS_W - 60)
            y  = rng.uniform(-50, 0)
            vx = rng.uniform(-2.0, 2.0)
            vy = rng.uniform(3.5, 8.0)
            s  = rng.uniform(5, 13)
            c  = rng.choice(COLOR_HEX)
            iid = self.canvas.create_rectangle(
                x, y, x + s, y + s, fill=c, outline="", tags="confetti"
            )
            self._pieces.append({"id": iid, "x": x, "y": y,
                                  "vx": vx, "vy": vy, "s": s})
        self._tick()

    def stop(self) -> None:
        self._running = False
        self.canvas.delete("confetti")
        self._pieces = []

    def _tick(self) -> None:
        if not self._running:
            return
        still_alive = []
        for p in self._pieces:
            p["x"] += p["vx"]
            p["y"] += p["vy"]
            self.canvas.coords(p["id"],
                               p["x"], p["y"],
                               p["x"] + p["s"], p["y"] + p["s"])
            if p["y"] < CANVAS_H + 20:
                still_alive.append(p)
            else:
                self.canvas.delete(p["id"])
        self._pieces = still_alive
        if self._pieces:
            self.canvas.after(18, self._tick)
        else:
            self._running = False


# ─────────────────────────────────────────────────────────────────
# MAIN APPLICATION
# ─────────────────────────────────────────────────────────────────
class App:
    """
    Top-level controller.  Owns the Tk root, canvas, HUD widgets, and
    coordinates puzzle state with the drawing layer.
    """

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Ring Dial Codebreaker")
        root.configure(bg=BG_COLOR)
        root.resizable(False, False)

        self._levels        = build_levels()
        self._level_idx     = 0
        self._puzzle:       RingPuzzle      # set in _load_level
        self._ring_view:    RingView        # set in _load_level
        self._undo_stack:   list[Move] = []
        self._move_count    = 0
        self._hints_left    = MAX_HINTS
        self._animating     = False
        self._selected_ring = 0
        self._par_moves     = 0
        self._timer_start   = 0.0
        self._timer_running = False
        self._solver        = Solver()
        self._drag_state:   dict = {}

        self._build_ui()
        self._load_level(0)

    # ── UI construction ──────────────────────────────────────────
    def _build_ui(self) -> None:
        root = self.root

        # ── Left: game canvas ────────────────────────────────────
        self._canvas = tk.Canvas(
            root, width=CANVAS_W, height=CANVAS_H,
            bg=BG_COLOR, highlightthickness=0,
        )
        self._canvas.grid(row=0, column=0, padx=12, pady=12)

        # ── Right: HUD panel ─────────────────────────────────────
        self._right = tk.Frame(root, bg=BG_COLOR)
        self._right.grid(row=0, column=1, padx=(0, 14), pady=12, sticky="ns")

        # Title
        tk.Label(
            self._right, text="RING DIAL\nCODEBREAKER",
            font=FONT_TITLE, bg=BG_COLOR, fg=LOCK_LINE_COLOR, justify="center",
        ).pack(pady=(0, 10))

        # Stats block
        info = tk.Frame(self._right, bg=HUD_BG, bd=1, relief="sunken",
                        padx=10, pady=8)
        info.pack(fill="x", pady=(0, 8))
        self._lbl_level  = self._stat_row(info, "Level:",      "1 / 8")
        self._lbl_moves  = self._stat_row(info, "Moves:",      "0")
        self._lbl_par    = self._stat_row(info, "Par:",        "—")
        self._lbl_timer  = self._stat_row(info, "Time:",       "0:00")
        self._lbl_hints  = self._stat_row(info, "Hints left:", str(MAX_HINTS))

        # Placeholder for TargetCard (replaced each level load)
        self._target_card_frame = tk.Frame(self._right, bg=BG_COLOR)
        self._target_card_frame.pack(fill="x", pady=(0, 8))

        # Ring control buttons (placeholder frame rebuilt each level)
        sel = tk.Frame(self._right, bg=HUD_BG, bd=1, relief="sunken",
                       padx=6, pady=6)
        sel.pack(fill="x", pady=(0, 8))
        tk.Label(sel, text="RING CONTROLS", font=FONT_SMALL,
                 bg=HUD_BG, fg=LOCK_LINE_COLOR).pack()
        self._ring_btn_frame = tk.Frame(sel, bg=HUD_BG)
        self._ring_btn_frame.pack()
        self._ring_btns: list[tk.Frame] = []

        # Action buttons
        btn_area = tk.Frame(self._right, bg=BG_COLOR)
        btn_area.pack(fill="x")
        for label, cmd in [
            ("↩  Undo",      self._undo),
            ("↺  Reset",     self._reset),
            ("💡  Hint",     self._hint),
            ("▶  Next Level", self._next_level),
        ]:
            tk.Button(
                btn_area, text=label, command=cmd,
                bg=BTN_BG, fg=BTN_FG,
                activebackground=BTN_ABG, activeforeground=BTN_AFG,
                font=FONT_NORMAL, relief="flat",
                padx=8, pady=5, cursor="hand2",
            ).pack(fill="x", pady=2)

        # Keyboard bindings
        root.bind("<Left>",  lambda e: self._key_rotate(-1))
        root.bind("<Right>", lambda e: self._key_rotate(1))
        root.bind("<Up>",    lambda e: self._key_select(-1))
        root.bind("<Down>",  lambda e: self._key_select(1))
        root.bind("<z>",     lambda e: self._undo())
        root.bind("<r>",     lambda e: self._reset())

        # Mouse bindings on canvas
        self._canvas.bind("<Button-1>",       self._mouse_press)
        self._canvas.bind("<ButtonRelease-1>", self._mouse_release)
        self._canvas.bind("<B1-Motion>",      self._mouse_drag)
        self._canvas.bind("<MouseWheel>",     self._mouse_wheel)
        self._canvas.bind("<Button-4>",       self._mouse_wheel)  # Linux scroll up
        self._canvas.bind("<Button-5>",       self._mouse_wheel)  # Linux scroll down

    @staticmethod
    def _stat_row(parent: tk.Frame, key: str, val: str) -> tk.Label:
        row = tk.Frame(parent, bg=HUD_BG)
        row.pack(fill="x", pady=1)
        tk.Label(row, text=key, font=FONT_SMALL, bg=HUD_BG, fg="#888",
                 width=10, anchor="w").pack(side="left")
        lbl = tk.Label(row, text=val, font=FONT_SMALL, bg=HUD_BG, fg=HUD_FG,
                       anchor="w")
        lbl.pack(side="left")
        return lbl

    # ── level loading ────────────────────────────────────────────
    def _load_level(self, idx: int) -> None:
        self._level_idx     = idx
        self._puzzle        = self._levels[idx].clone()
        self._undo_stack    = []
        self._move_count    = 0
        self._hints_left    = MAX_HINTS
        self._animating     = False
        self._selected_ring = 0
        self._canvas.delete("win_banner")

        # Compute par (solver on fresh clone)
        sol = self._solver.solve(self._puzzle.clone())
        self._par_moves = len(sol)

        # Update stat labels
        self._lbl_level.config(text=f"{idx + 1} / {len(self._levels)}")
        self._lbl_moves.config(text="0")
        self._lbl_par.config(text=str(self._par_moves) if self._par_moves else "—")
        self._lbl_hints.config(text=str(MAX_HINTS))

        # Rebuild TargetCard inside its dedicated frame
        for w in self._target_card_frame.winfo_children():
            w.destroy()
        self._target_card = TargetCard(self._target_card_frame, self._puzzle)
        self._target_card.pack(fill="x")

        # Rebuild per-ring < / > buttons
        for w in self._ring_btn_frame.winfo_children():
            w.destroy()
        self._ring_btns = []
        for r in range(self._puzzle.n_rings):
            row = tk.Frame(self._ring_btn_frame, bg=HUD_BG)
            row.pack(fill="x", pady=1)
            tk.Button(row, text="<",
                      command=lambda r=r: self._btn_rotate(r, -1),
                      bg=BTN_BG, fg=BTN_FG, font=FONT_SMALL,
                      width=2, relief="flat", cursor="hand2").pack(side="left")
            lbl = tk.Label(row, text=f" Ring {r + 1} ", font=FONT_SMALL,
                           bg=HUD_BG, fg=HUD_FG)
            lbl.pack(side="left")
            lbl.bind("<Button-1>", lambda e, r=r: self._select_ring(r))
            tk.Button(row, text=">",
                      command=lambda r=r: self._btn_rotate(r, 1),
                      bg=BTN_BG, fg=BTN_FG, font=FONT_SMALL,
                      width=2, relief="flat", cursor="hand2").pack(side="left")
            self._ring_btns.append(row)

        # Build ring view & lock/confetti helpers
        self._ring_view  = RingView(self._canvas, self._puzzle)
        self._lock_icon  = LockIcon(self._canvas)
        self._confetti   = Confetti(self._canvas)

        # Start timer
        self._timer_start   = time.monotonic()
        self._timer_running = True
        self._tick_timer()

        self._full_redraw()

    # ── drawing ──────────────────────────────────────────────────
    def _full_redraw(self) -> None:
        self._canvas.delete("bg")
        # Simulated radial gradient using layered rectangles
        for i in range(10):
            f    = i / 10
            dark = int(26 + f * 12)
            tint = int(dark * 1.5)
            col  = f"#{dark:02X}{dark:02X}{min(255, tint):02X}"
            self._canvas.create_rectangle(
                i * 35, i * 35,
                CANVAS_W - i * 35, CANVAS_H - i * 35,
                fill=col, outline="", tags="bg",
            )

        flags = self._match_flags()
        self._ring_view.draw(self._selected_ring, flags)
        draw_lock_line(self._canvas, self._puzzle.n_rings)
        self._lock_icon.draw(self._lock_state())
        self._target_card.redraw(flags)
        self._update_ring_highlight()

    def _match_flags(self) -> list[bool]:
        return [self._puzzle.is_match(r) for r in range(self._puzzle.n_rings)]

    def _lock_state(self) -> str:
        n_match = sum(1 for r in range(self._puzzle.n_rings)
                      if self._puzzle.is_match(r))
        if n_match == self._puzzle.n_rings:
            return "open"
        if n_match > 0:
            return "partial"
        return "locked"

    def _update_ring_highlight(self) -> None:
        for r, row in enumerate(self._ring_btns):
            active = (r == self._selected_ring)
            bg = RING_STROKE_SEL if active else HUD_BG
            row.config(bg=bg)
            for child in row.winfo_children():
                child.config(bg=bg)

    def _post_rotate_refresh(self) -> None:
        """Refresh HUD and drawing after a rotation completes."""
        flags = self._match_flags()
        self._ring_view.draw(self._selected_ring, flags)
        draw_lock_line(self._canvas, self._puzzle.n_rings)
        self._lock_icon.draw(self._lock_state())
        self._target_card.redraw(flags)
        self._update_ring_highlight()

    # ── rotation (core) ──────────────────────────────────────────
    def _do_rotate(self, ring: int, steps: int) -> None:
        """Apply a rotation with animation; block further input until done."""
        if self._animating:
            return
        if steps == 0:
            return
        self._animating = True
        self._canvas.delete("hint_label")
        pre_flags = self._match_flags()

        def on_complete() -> None:
            move = self._puzzle.rotate(ring, steps)
            if len(self._undo_stack) >= MAX_UNDO:
                self._undo_stack.pop(0)
            self._undo_stack.append(move)
            self._move_count += 1
            self._lbl_moves.config(text=str(self._move_count))
            self._animating = False
            self._post_rotate_refresh()
            if self._puzzle.is_solved():
                self._win()

        self._ring_view.start_rotation_anim(
            ring, steps, on_complete,
            selected=(ring == self._selected_ring),
            match_flags=pre_flags,
        )

    # ── input handlers ───────────────────────────────────────────
    def _btn_rotate(self, ring: int, steps: int) -> None:
        self._select_ring(ring)
        self._do_rotate(ring, steps)

    def _key_rotate(self, steps: int) -> None:
        self._do_rotate(self._selected_ring, steps)

    def _key_select(self, delta: int) -> None:
        n = self._puzzle.n_rings
        self._select_ring((self._selected_ring + delta) % n)

    def _select_ring(self, ring: int) -> None:
        self._selected_ring = ring
        flags = self._match_flags()
        self._ring_view.draw(self._selected_ring, flags)
        self._update_ring_highlight()

    # Mouse drag
    def _mouse_press(self, event: tk.Event) -> None:
        r = self._ring_at(event.x, event.y)
        if r is not None:
            self._select_ring(r)
            ang = self._angle(event.x, event.y)
            self._drag_state = {"ring": r, "start": ang, "last": ang}

    def _mouse_drag(self, event: tk.Event) -> None:
        if self._drag_state:
            self._drag_state["last"] = self._angle(event.x, event.y)

    def _mouse_release(self, event: tk.Event) -> None:
        if not self._drag_state:
            return
        r     = self._drag_state["ring"]
        delta = self._drag_state["last"] - self._drag_state["start"]
        self._drag_state = {}
        if r is None:
            return
        # Normalise to (-180, 180]
        if delta > 180:
            delta -= 360
        if delta < -180:
            delta += 360
        step_deg = 360.0 / self._puzzle.n_segs[r]
        steps = round(delta / step_deg)
        if steps:
            self._do_rotate(r, steps)

    def _mouse_wheel(self, event: tk.Event) -> None:
        r = self._ring_at(event.x, event.y)
        if r is None:
            r = self._selected_ring
        delta = getattr(event, "delta", 0)
        if event.num == 4:
            delta = 120
        if event.num == 5:
            delta = -120
        steps = 1 if delta > 0 else -1
        self._select_ring(r)
        self._do_rotate(r, steps)

    @staticmethod
    def _angle(x: float, y: float) -> float:
        return math.degrees(math.atan2(-(y - CENTER_Y), x - CENTER_X))

    def _ring_at(self, x: float, y: float) -> Optional[int]:
        d = math.hypot(x - CENTER_X, y - CENTER_Y)
        for r in range(self._puzzle.n_rings):
            inner, outer, _ = self._ring_view.ring_bounds(r)
            if inner <= d <= outer:
                return r
        return None

    # ── undo / reset ─────────────────────────────────────────────
    def _undo(self) -> None:
        if self._animating or not self._undo_stack:
            return
        move = self._undo_stack.pop()
        self._puzzle.undo_move(move)
        self._move_count = max(0, self._move_count - 1)
        self._lbl_moves.config(text=str(self._move_count))
        self._post_rotate_refresh()

    def _reset(self) -> None:
        if self._animating:
            return
        self._puzzle.set_state(self._levels[self._level_idx].state())
        self._undo_stack = []
        self._move_count = 0
        self._lbl_moves.config(text="0")
        self._full_redraw()

    # ── hint ─────────────────────────────────────────────────────
    def _hint(self) -> None:
        if self._animating or self._hints_left <= 0:
            return
        moves = self._solver.solve(self._puzzle)
        if not moves:
            return
        self._hints_left -= 1
        self._lbl_hints.config(text=str(self._hints_left))

        ring, steps = moves[0]
        direction   = "CW >" if steps > 0 else "CCW <"

        self._canvas.delete("hint_label")
        _, outer, _ = self._ring_view.ring_bounds(ring)
        lx, ly = _polar(CENTER_X, CENTER_Y, outer + 20, 0)
        self._canvas.create_text(
            lx, ly,
            text=f"Hint → R{ring + 1} {direction}",
            fill=LOCK_LINE_COLOR, font=FONT_SMALL,
            anchor="w", tags="hint_label",
        )
        self._select_ring(ring)

    # ── win sequence ─────────────────────────────────────────────
    def _win(self) -> None:
        self._timer_running = False
        elapsed = time.monotonic() - self._timer_start
        elapsed_str = f"{int(elapsed) // 60}:{int(elapsed) % 60:02d}"

        par   = max(1, self._par_moves)
        ratio = self._move_count / par
        stars = 3 if ratio <= 1.2 else (2 if ratio <= 2.0 else 1)
        star_str = "★" * stars + "☆" * (3 - stars)

        # Spin all rings once as a celebration
        self._spin_celebration(
            steps_done=0,
            total=self._puzzle.n_segs[0],
            callback=lambda: self._show_win_banner(star_str, elapsed_str),
        )

    def _spin_celebration(
        self, steps_done: int, total: int, callback: callable
    ) -> None:
        if steps_done >= total:
            callback()
            return
        for r in range(self._puzzle.n_rings):
            self._puzzle.offsets[r] = (
                self._puzzle.offsets[r] + 1
            ) % self._puzzle.n_segs[r]
        self._ring_view.draw(-1, [True] * self._puzzle.n_rings)
        self.root.after(
            55,
            lambda: self._spin_celebration(steps_done + 1, total, callback),
        )

    def _show_win_banner(self, stars: str, elapsed: str) -> None:
        self._confetti.start()
        c = self._canvas
        # Dim overlay
        c.create_rectangle(0, 0, CANVAS_W, CANVAS_H,
                           fill="#000000", stipple="gray50",
                           outline="", tags="win_banner")
        # Banner box
        bx1, by1, bx2, by2 = 130, 200, 570, 470
        c.create_rectangle(bx1, by1, bx2, by2,
                           fill=HUD_BG, outline=LOCK_LINE_COLOR,
                           width=3, tags="win_banner")
        c.create_text(350, 245, text="🔓  UNLOCKED!",
                      fill=MATCH_GLOW, font=FONT_LARGE, tags="win_banner")
        c.create_text(350, 295,
                      text=f"Level {self._level_idx + 1} complete",
                      fill=HUD_FG, font=FONT_NORMAL, tags="win_banner")
        c.create_text(350, 335, text=stars,
                      fill=LOCK_LINE_COLOR,
                      font=("Consolas", 32), tags="win_banner")
        c.create_text(350, 385,
                      text=f"Moves: {self._move_count}   Par: {self._par_moves}",
                      fill=HUD_FG, font=FONT_NORMAL, tags="win_banner")
        c.create_text(350, 415, text=f"Time: {elapsed}",
                      fill=HUD_FG, font=FONT_NORMAL, tags="win_banner")

        # "Next Level" clickable area
        c.create_rectangle(190, 430, 360, 458,
                           fill=BTN_BG, outline=LOCK_LINE_COLOR,
                           width=1, tags="win_banner")
        c.create_text(275, 444, text="Next Level ▶",
                      fill=BTN_FG, font=FONT_SMALL, tags="win_banner")
        c.tag_bind("win_banner", "<Button-1>",
                   lambda e: self._next_level())

    def _next_level(self) -> None:
        if hasattr(self, "_confetti") and self._confetti._running:
            self._confetti.stop()
        self._canvas.delete("win_banner")
        self._load_level((self._level_idx + 1) % len(self._levels))

    # ── timer ────────────────────────────────────────────────────
    def _tick_timer(self) -> None:
        if not self._timer_running:
            return
        elapsed = int(time.monotonic() - self._timer_start)
        self._lbl_timer.config(text=f"{elapsed // 60}:{elapsed % 60:02d}")
        self.root.after(500, self._tick_timer)


# ─────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────
def main() -> None:
    root = tk.Tk()
    root.configure(bg=BG_COLOR)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
