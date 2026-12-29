"""Raw mouse counts straight from the kernel, before KDE or any game touches them."""
import fcntl
import os
import select
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

EVENT = np.dtype([("sec", "i8"), ("usec", "i8"), ("type", "u2"), ("code", "u2"), ("value", "i4")])
EV_SYN, EV_KEY, EV_REL = 0, 1, 2
BTN_LEFT = 0x110
EVIOCGRAB = 0x40044590


def _bit(node, kind, bit):
    words = (node / "device/capabilities" / kind).read_text().split()[::-1]
    return bit // 64 < len(words) and int(words[bit // 64], 16) >> bit % 64 & 1


def find(pid, root=Path("/sys/class/input")):
    """Path of the event node that carries this mouse's movement and left button."""
    for node in sorted(root.glob("event*"), key=lambda p: int(p.name[5:])):
        ids = node / "device/id"
        try:
            same = int((ids / "vendor").read_text(), 16) == 0x1532 and int((ids / "product").read_text(), 16) == pid
        except (OSError, ValueError):
            continue
        if same and _bit(node, "rel", 0) and _bit(node, "rel", 1) and _bit(node, "key", BTN_LEFT):
            return f"/dev/input/{node.name}"
    return None


class RawMouse(threading.Thread):
    def __init__(self, path):
        super().__init__(daemon=True)
        self.path = path
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self.lock = threading.Lock()
        self.dx = self.dy = 0
        self.presses = []  # True = left button down, False = up
        self.stamps = deque(maxlen=4096)
        self.grabbed = False
        self.beat = 0.0
        self.running = True
        self.error = None

    def grab(self, on):
        """While grabbed, only RazPal gets the mouse: the desktop pointer stands still."""
        self.beat = time.monotonic()
        if on != self.grabbed:
            fcntl.ioctl(self.fd, EVIOCGRAB, int(on))
            self.grabbed = on

    def take(self):
        """Movement and clicks since the last call."""
        with self.lock:
            self.beat = time.monotonic()
            out = self.dx, self.dy, self.presses
            self.dx = self.dy = 0
            self.presses = []
            return out

    def rate(self):
        """Reports per second while the mouse was moving, or None if it barely moved."""
        with self.lock:
            stamps = np.array(self.stamps)
        if len(stamps) < 60:
            return None
        gaps = np.diff(stamps[stamps > stamps[-1] - 0.5])
        gaps = gaps[(gaps >= 0) & (gaps < 0.01)]  # longer gaps mean the hand stopped
        return len(gaps) / gaps.sum() if len(gaps) >= 50 and gaps.sum() > 0 else None

    def feed(self, data):
        ev = np.frombuffer(data, EVENT)
        rel = ev[ev["type"] == EV_REL]
        syn = ev[(ev["type"] == EV_SYN) & (ev["code"] == 0)]
        left = ev[(ev["type"] == EV_KEY) & (ev["code"] == BTN_LEFT)]
        with self.lock:
            self.dx += int(rel["value"][rel["code"] == 0].sum())
            self.dy += int(rel["value"][rel["code"] == 1].sum())
            self.presses += [bool(v) for v in left["value"]]
            self.stamps.extend((syn["sec"] + syn["usec"] / 1e6).tolist())

    def run(self):
        try:
            while self.running:
                if self.grabbed and time.monotonic() - self.beat > 1.5:
                    self.grab(False)  # window froze: give the mouse back
                if select.select([self.fd], [], [], 0.2)[0]:
                    self.feed(os.read(self.fd, EVENT.itemsize * 512))
                    time.sleep(0.001)  # batches 8000 reports a second into 1000 wake-ups
        except OSError as e:  # unplugged
            self.error = e
        finally:
            os.close(self.fd)

    def stop(self):
        self.running = False
        self.join(1)
