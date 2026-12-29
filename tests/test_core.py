"""Run with: python -m unittest discover tests   (needs no mouse)"""
import math
import json
import os
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
try:
    import openrazer.client  # noqa: F401
except ImportError:  # the logic below never talks to the driver
    sys.modules["openrazer"] = ModuleType("openrazer")
    sys.modules["openrazer.client"] = m = ModuleType("openrazer.client")
    m.DeviceManager = m.DaemonNotFound = object
    sys.modules.setdefault("dbus", ModuleType("dbus"))

from razpal import config, mouse, raw, trials, tune  # noqa: E402

CFG = {"stages": [326, 800, 1600], "hz": 500}


def state(dpi=326, reported=1, stages=(326, 800, 1600), hz=500):
    return mouse.State((dpi, dpi), reported, [(s, s) for s in stages], hz)


class Mouse(unittest.TestCase):
    def test_button_press_is_allowed_but_foreign_values_are_not(self):
        self.assertEqual(mouse.drift(state(), CFG), [])
        self.assertEqual(mouse.drift(state(800, 2), CFG), [])
        self.assertEqual(mouse.drift(state(1800), CFG), ["DPI 1800"])
        self.assertEqual(len(mouse.drift(state(400, 1, (400, 800), 8000), CFG)), 3)

    def test_mice_without_stages_or_without_dpi(self):
        one = {"stages": [900], "hz": 1000}
        self.assertEqual(mouse.drift(state(900, 1, (900,), 1000), one), [])
        self.assertEqual(mouse.drift(state(1800, 1, (1800,), 1000), one), ["DPI 1800"])
        none = mouse.State(None, 1, [], 500)
        self.assertEqual(mouse.adopt(none), [])
        self.assertEqual(mouse.drift(none, {"stages": [], "hz": 500}), [])
        self.assertEqual(mouse.drift(none, {"stages": [], "hz": 1000}), ["500 Hz"])

    def test_rounded_dpi_is_taken_over_but_foreign_dpi_is_not(self):
        profile = {"stages": [800], "hz": 1000}
        mouse.settle(state(794, 1, (794,), 1000), profile)
        self.assertEqual(profile["stages"], [794])
        mouse.settle(state(1800, 1, (1800,), 1000), profile)
        self.assertEqual(profile["stages"], [794])

    def test_sleeping_mouse_is_never_adopted(self):
        class Dev:
            dpi, poll_rate, dpi_stages = (0, 0), 1000, (0, [])
            has = staticmethod(lambda c: c in ("dpi", "poll_rate", "dpi_stages"))
        with self.assertRaises(mouse.Asleep):
            mouse.read(Dev)

    def test_settings_from_1_0_are_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(config, "CONFIG", Path(tmp, "config.json")):
                config.CONFIG.write_text(json.dumps({"stages": [326, 800], "colors": ["red", "green"], "hz": 500, "kde": False, "logo": None,
                                                     "game": "CS2", "sens": 2.241, "mode": "fps", "result": {"best": 400}}))
                cfg = config.load()
                self.assertEqual(cfg["mice"]["0091"], {"stages": [326, 800], "colors": ["red", "green"], "hz": 500, "lights": None})
                self.assertEqual((cfg["neutral"], cfg["sens"], cfg["mode"], cfg["result"]["mouse"]), (False, 2.241, "fps", "0091"))
                config.save(cfg)
                self.assertEqual(config.load(), cfg)

    def test_first_run_keeps_the_current_feel(self):
        # OpenRazer forced 326 while the red colour still stores 400.
        s = state(326, 1, (400, 800, 1600))
        self.assertIsNone(mouse.active(s))
        self.assertEqual(mouse.adopt(s), [326, 800, 1600])
        self.assertEqual(mouse.adopt(state(800, 2)), [326, 800, 1600])
        # Another program chose the second DPI, but the mouse still reports the first stage.
        self.assertEqual(mouse.stage_to_keep(state(800, 1)), 2)


class Raw(unittest.TestCase):
    def feeder(self):
        r = raw.RawMouse.__new__(raw.RawMouse)
        r.lock, r.stamps, r.presses, r.dx, r.dy = raw.threading.Lock(), raw.deque(maxlen=4096), [], 0, 0
        return r

    def test_counts_clicks_and_rate(self):
        for hz in (125, 500, 1000, 8000):
            r, ev = self.feeder(), []
            for i in range(600):
                us = round(i * 1e6 / hz)
                stamp = (100 + us // 10**6, us % 10**6)
                ev += [(*stamp, 2, 0, 2), (*stamp, 2, 1, -1), (*stamp, 0, 0, 0)]
            ev += [(200, 0, 1, raw.BTN_LEFT, 1), (200, 0, 1, raw.BTN_LEFT, 0)]
            r.feed(np.array(ev, raw.EVENT).tobytes())
            self.assertAlmostEqual(r.rate() / hz, 1, delta=0.02)
            self.assertEqual(r.take()[:3], (1200, -600, [True, False]))


    def test_finds_the_pointer_node_and_reads_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, pid, rel, key in (("event4", "0091", "0", "1000003 0 0 0"), ("event10", "0091", "1943", "1f0000 0 0 0 0"), ("event2", "0099", "1943", "1f0000 0 0 0 0")):
                d = Path(tmp, name, "device")
                (d / "id").mkdir(parents=True)
                (d / "capabilities").mkdir()
                for f, v in (("id/vendor", "1532"), ("id/product", pid), ("capabilities/rel", rel), ("capabilities/key", key)):
                    (d / f).write_text(v + "\n")
            self.assertEqual(raw.find(0x91, Path(tmp)), "/dev/input/event10")
            fifo = str(Path(tmp, "fifo"))
            os.mkfifo(fifo)
            r = raw.RawMouse(fifo)
            r.start()
            fd = os.open(fifo, os.O_WRONLY)
            os.write(fd, np.array([(1, 0, 2, 0, 7), (1, 0, 0, 0, 0)], raw.EVENT).tobytes())
            time.sleep(0.1)
            self.assertEqual(r.take(), (7, 0, []))
            r.stop()
            os.close(fd)
            self.assertFalse(r.is_alive())


def play(trial, world, rng, seconds=200):
    """A crude player: moves 14 % of the remaining way each 60th of a second, with a shaky hand."""
    t = 0
    while not trial.finished:
        ex, ey = trial.target[0] - trial.pos[0], trial.target[1] - trial.pos[1]
        k = 0.14 / world.gain
        near = math.hypot(ex, ey) < trial.radius * 0.7
        trial.step(1 / 60, round(ex * k * rng.uniform(0.6, 1.4) + rng.choice((-1, 0, 1))), round(ey * k * rng.uniform(0.6, 1.4) + rng.choice((-1, 0, 1))),
                   [True, False] if near and rng.random() < 0.3 else [])
        t += 1 / 60
        assert t < seconds, f"{trial.name} never ended"


class Trials(unittest.TestCase):
    def test_every_test_finishes_and_scores(self):
        rng = random.Random(1)
        for world in (trials.World.desktop(1920, 1080), trials.World.desktop(1280, 720), trials.World.game("CS2", 2.241)):
            for t in trials.battery(world, rng):
                play(t, world, rng)
                self.assertGreater(t.score, 0)
                self.assertTrue(math.isfinite(t.score))

    def test_misses_lower_the_score_and_overshoot_is_seen(self):
        world = trials.World.desktop(1920, 1080)
        clean, sloppy = (trials.Pointing(world, "flick", [400] * 6, 26, random.Random(3)) for _ in range(2))
        for t, miss in ((clean, False), (sloppy, True)):
            while not t.finished:
                gx, gy = t.target[0] - t.pos[0], t.target[1] - t.pos[1]
                if miss:
                    t.step(0.1, gx * 1.2, gy * 1.2, [True])
                    gx, gy = t.target[0] - t.pos[0], t.target[1] - t.pos[1]
                t.step(0.4, gx, gy, [True])
        self.assertEqual(clean.overshoot, 0)
        self.assertGreater(sloppy.overshoot, 0.5)
        self.assertGreater(clean.score, sloppy.score * 1.5)

    def test_full_turn_matches_cs2(self):
        w = trials.World.game("CS2", 2.241)
        self.assertAlmostEqual(360 / w.gain / 326 * 2.54, 56.9, delta=0.05)


class Tune(unittest.TestCase):
    def run_session(self, peak, noise, seed, floor=100, ceiling=6400):
        s, r, i = tune.Session(326, floor, ceiling, seed), random.Random(seed), 0
        while (dpi := s.next_dpi()) is not None:
            x = math.log2(dpi / 326)
            s.add(dpi, {k: math.exp(-0.12 * (x - peak) ** 2 + 0.01 * i + r.gauss(0, noise)) for k in tune.WEIGHTS}, 0)
            i += 1
        return s.result()

    def test_finds_the_peak(self):
        errors = [math.log2(self.run_session(p, 0.07, k)["best"] / 326) - p for p in (-0.6, 0, 0.8) for k in range(60)]
        self.assertLess(np.median(np.abs(errors)), 0.16)

    def test_says_keep_when_already_right(self):
        self.assertGreater(np.mean([self.run_session(0, 0.07, k)["keep"] for k in range(60)]), 0.5)
        self.assertLess(np.mean([self.run_session(0.8, 0.07, k)["keep"] for k in range(60)]), 0.05)

    def test_slower_speeds_are_tested_whatever_the_swipe_says(self):
        for floor in (100, 300, 2000):
            for peak in (-0.8, 0.8):
                r = self.run_session(peak, 0.02, 1, floor)
                self.assertLessEqual(min(p[0] for p in r["points"]), 164)
                self.assertAlmostEqual(math.log2(r["best"] / 326), peak, delta=0.15)

    def test_best_beyond_the_range_is_reported(self):
        self.assertEqual([self.run_session(p, 0.02, 1)["edge"] for p in (-3, 0, 3)], [-1, 0, 1])

    def test_old_sensors_are_never_pushed_past_their_limit(self):
        for ceiling in (326, 400, 1800):
            r = self.run_session(0.5, 0.07, 1, 100, ceiling)
            self.assertLessEqual(max(p[0] for p in r["points"]), ceiling)
            self.assertLessEqual(r["best"], ceiling + 5)


if __name__ == "__main__":
    unittest.main()
