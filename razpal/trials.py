"""The tests themselves, without any drawing. Units are pixels (desktop) or degrees (FPS)."""
import math
import random
from dataclasses import dataclass

YAW = {"CS2": 0.022, "Overwatch 2": 0.0066}  # degrees per mouse count at in-game sensitivity 1


@dataclass
class World:
    """How far one mouse count moves you, and how big things are."""
    fps: bool
    gain: float
    width: float
    height: float

    @classmethod
    def desktop(cls, width, height, gain=1.0):
        return cls(False, gain, width, height)  # speed 0, acceleration off: 1 count = 1 pixel

    @classmethod
    def game(cls, name, sens):
        return cls(True, YAW[name] * sens, 360, 36)

    def min_dpi(self, reach_cm):
        """Lowest DPI that still crosses the screen, or turns 180 degrees, in one comfortable swipe."""
        span = 180 if self.fps else self.width
        return span / self.gain / (reach_cm / 2.54)


class Pointing:
    """Click targets one after another. Score = Fitts throughput x click accuracy."""
    WARMUP = 2

    def __init__(self, world, name, distances, radius, rng):
        self.world, self.name, self.radius, self.rng = world, name, radius, rng
        dists = list(distances)
        rng.shuffle(dists)
        self.todo = [rng.choice(distances) for _ in range(self.WARMUP)] + dists
        self.total, self.done = len(self.todo), 0
        self.pos = (0.0, 0.0) if world.fps else (world.width / 2, world.height / 2)
        self.clicks = self.hits = self.over = 0
        self.bits = self.seconds = 0.0
        self._next()

    def _fits(self, x, y):
        pad = self.radius + (0 if self.world.fps else 40)
        if self.world.fps:
            return abs(y) <= self.world.height / 2
        return pad <= x <= self.world.width - pad and pad <= y <= self.world.height - pad

    def _next(self):
        self.dist = d = self.todo.pop(0)
        x, y = self.pos
        while True:
            a = self.rng.uniform(0, 2 * math.pi)
            if self._fits(x + d * math.cos(a), y + d * math.sin(a)):
                break
            d *= 0.98  # a corner with little room: shorten rather than loop forever
        self.dist = d
        self.start, self.target = self.pos, (x + d * math.cos(a), y + d * math.sin(a))
        self.clock, self.far = 0.0, 0.0

    def step(self, dt, dx, dy, presses):
        self.clock += dt
        x, y = self.pos[0] + dx * self.world.gain, self.pos[1] + dy * self.world.gain
        if not self.world.fps:
            x, y = min(max(x, 0), self.world.width), min(max(y, 0), self.world.height)
        self.pos = x, y
        ux, uy = (self.target[0] - self.start[0]) / self.dist, (self.target[1] - self.start[1]) / self.dist
        self.far = max(self.far, (x - self.start[0]) * ux + (y - self.start[1]) * uy)
        for down in presses:
            if down and not self.finished:
                self._click()

    def _click(self):
        scored = self.done >= self.WARMUP
        hit = math.dist(self.pos, self.target) <= self.radius
        if scored:
            self.clicks += 1
        if not hit:
            return
        if scored:
            self.hits += 1
            self.over += self.far > self.dist + self.radius
            self.bits += math.log2(self.dist / (2 * self.radius) + 1)
            self.seconds += self.clock
        self.done += 1
        if self.todo:
            self._next()

    @property
    def finished(self):
        return self.done >= self.total

    @property
    def score(self):
        return self.bits / self.seconds * self.hits / self.clicks

    @property
    def overshoot(self):
        return self.over / self.hits


class Tracking:
    """Stay on a moving target. Score = how close you stay, from 0 to 1."""
    SECONDS, WARMUP = 13.0, 1.5
    name = "tracking"

    def __init__(self, world, rng):
        self.world = world
        if world.fps:
            self.mid, self.amp, self.radius = (0.0, 0.0), (17.0, 4.0), 1.6
        else:
            self.mid = (world.width / 2, world.height / 2)
            self.amp, self.radius = (world.width * 0.26, world.height * 0.24), 30
        self.phase = [rng.uniform(0, 2 * math.pi) for _ in range(4)]
        self.clock = self.sum = self.time = 0.0
        self.target = self._at(0)
        self.pos = self.target

    def _at(self, t):
        a, b, c, d = self.phase
        return (self.mid[0] + self.amp[0] * (0.65 * math.sin(1.1 * t + a) + 0.35 * math.sin(2.7 * t + b)),
                self.mid[1] + self.amp[1] * (0.65 * math.sin(0.9 * t + c) + 0.35 * math.sin(2.3 * t + d)))

    def step(self, dt, dx, dy, presses):
        self.clock += dt
        self.pos = self.pos[0] + dx * self.world.gain, self.pos[1] + dy * self.world.gain
        self.target = self._at(self.clock)
        if self.clock > self.WARMUP:
            self.time += dt
            self.sum += dt / (1 + (math.dist(self.pos, self.target) / self.radius) ** 2)

    @property
    def finished(self):
        return self.clock >= self.SECONDS

    @property
    def score(self):
        return max(self.sum / self.time, 0.01)


def battery(world, rng=random):
    """The three tests of one round. Every round uses the same distances, so rounds compare fairly."""
    if world.fps:
        flick, small = [9, 11, 13, 15, 18, 21, 24, 27, 30, 33, 36, 39, 12, 25], [1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5, 6]
        big_r, small_r = 1.3, 0.45
    else:
        flick, small = [260, 300, 340, 380, 420, 460, 500, 540, 580, 620, 660, 700, 740, 440], [50, 60, 70, 80, 90, 100, 110, 125, 140, 160]
        big_r, small_r = 26, 6
    return [Pointing(world, "flick", flick, big_r, rng), Pointing(world, "precision", small, small_r, rng), Tracking(world, rng)]
