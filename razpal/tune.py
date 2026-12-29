"""Chooses which DPI to test next and finds the best one from the scores.

Scores are noisy and people get better while they play, so the winner is not "the round with
the highest score". RazPal fits   score = a + b*x + c*x^2 + d*t   where x is DPI on a log
scale and t is time. The curve's top is the best DPI; d soaks up warming up or getting tired.
"""
import math
import random

import numpy as np

WEIGHTS = {"flick": 0.4, "precision": 0.3, "tracking": 0.3}
COARSE = [-1.0, -0.5, 0.0, 0.5, 1.0]  # in doublings of the current DPI
REFINE = [-0.45, -0.15, 0.15, 0.45]
ROUNDS = len(COARSE) + len(REFINE)
MAX_DPI = 6400


class Session:
    def __init__(self, current, floor, ceiling=MAX_DPI, seed=None):
        self.rng = random.Random(seed)
        self.current = current
        # The floor comes from the swipe test. Half the current DPI is always allowed: many people aim
        # best at a speed where they have to lift the mouse for a big turn.
        self.lo = math.log2(max(min(floor, current / 2), min(100, current)) / current)
        self.hi = math.log2(max(min(ceiling, MAX_DPI), current) / current)
        self.rounds = []  # (x, {test: score}, overshoot)
        self.queue = self._shuffled(COARSE)
        self.refined = False

    def _shuffled(self, xs):
        kept = sorted({min(max(x, self.lo), self.hi) for x in xs})
        if len(kept) < 4:  # a limit swallowed some: spread them over what is left
            kept = np.linspace(max(min(xs), self.lo), min(max(xs), self.hi), len(xs)).tolist()
        self.rng.shuffle(kept)
        return kept

    def next_dpi(self):
        """DPI for the coming round, or None when done."""
        if not self.queue and not self.refined:
            self.refined = True
            top = self.fit()["x"]
            self.queue = self._shuffled([top + r for r in REFINE])
        return round(self.current * 2 ** self.queue[0]) if self.queue else None

    def add(self, real_dpi, scores, overshoot):
        """real_dpi is what the mouse says it ran at, which is what counts."""
        self.queue.pop(0)
        self.rounds.append((math.log2(real_dpi / self.current), scores, overshoot))

    def combined(self):
        """One number per round: 0 = your average, 0.1 = about 10 % better."""
        y = np.zeros(len(self.rounds))
        for test, weight in WEIGHTS.items():
            logs = np.log([r[1][test] for r in self.rounds])
            y += weight * (logs - logs.mean())
        return y

    def fit(self):
        x = np.array([r[0] for r in self.rounds])
        y = self.combined()
        t = np.linspace(-0.5, 0.5, len(x))
        design = np.column_stack([np.ones_like(x), x, x**2, t])
        # Mild prior: sensitivity curves are gentle hills. Keeps one bad round from flipping the curve.
        mean0, precision0 = np.array([0, 0, -0.08, 0]), np.diag([0.0, 1 / 0.3**2, 1 / 0.06**2, 1 / 0.15**2])
        noise = 0.05
        for _ in range(5):
            cov = np.linalg.inv(design.T @ design / noise**2 + precision0)
            coef = cov @ (design.T @ y / noise**2 + precision0 @ mean0)
            noise = max(np.sqrt(np.mean((y - design @ coef) ** 2) * len(x) / max(len(x) - 3, 1)), 0.02)
        lo, hi = max(x.min() - 0.3, self.lo), min(x.max() + 0.3, self.hi)

        def top(b, c):
            c = np.minimum(c, -1e-4)
            return np.clip(-b / (2 * c), lo, hi)

        draws = np.random.default_rng(0).multivariate_normal(coef, cov, 4000)
        low, high = np.percentile(top(draws[:, 1], draws[:, 2]), [16, 84])
        best = float(top(coef[1], coef[2]))
        edge = 0 if lo + 0.02 < best < hi - 0.02 else 1 if best > 0 else -1
        return {"x": best, "edge": edge, "low": float(low), "high": float(high), "coef": coef.tolist(),
                "gain": float(coef[1] * best + coef[2] * best**2)}

    def result(self):
        f = self.fit()
        dpi = lambda x: self.current * 2**x
        trend = f["coef"][3] * np.linspace(-0.5, 0.5, len(self.rounds))
        return {
            "current": self.current,
            "best": max(round(dpi(f["x"]) / 10) * 10, 100),
            "low": round(dpi(f["low"])),
            "high": round(dpi(f["high"])),
            "keep": f["low"] <= 0 <= f["high"],  # current DPI is inside the best range
            "edge": f["edge"],  # 1 or -1: the best may lie beyond the fastest or slowest speed tested
            "gain": f["gain"],
            "coef": f["coef"][:3],
            "points": [[round(dpi(r[0])), float(s), r[2]] for r, s in zip(self.rounds, self.combined() - trend)],
        }
