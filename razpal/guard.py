"""Background service: puts RazPal's settings back when Polychromatic, OpenRazer or the desktop change them."""
import time

import dbus
from openrazer.client import DaemonNotFound

from . import config, desktop, mouse

INTERVAL = 3
WIRELESS_EVERY = 10  # checks to skip for battery mice, so asking them does not keep them awake


class Guard:
    def __init__(self):
        self.serials = None
        self.devs = []
        self.accepted = {}  # what each mouse answered after our last write
        self.count = 0

    def _find(self):
        serials = mouse.serials()
        if serials != self.serials:  # something was plugged in or out
            self.devs, self.accepted, self.count = mouse.mice(), {}, 0
            self.serials = serials

    def tick(self):
        """One check of every mouse. Returns a line describing what was put back, or None."""
        cfg = config.load()
        if not cfg["mice"] or config.paused():
            return None
        self._find()
        desk = desktop.current() if cfg["neutral"] else None
        fixed = []
        for dev in self.devs:
            profile = cfg["mice"].get(mouse.key(dev))
            if not profile:
                continue
            if not (dev.has("battery") and self.count % WIRELESS_EVERY):
                fixed += self._check(dev, profile)
            if desk and desk.neutralise(dev._pid):
                fixed.append(f"{desk.name} pointer speed or acceleration")
        self.count += 1
        return "Put back, overruling: " + ", ".join(fixed) if fixed else None

    def _check(self, dev, profile):
        name = mouse.key(dev)
        try:
            state = mouse.read(dev)
        except mouse.Asleep:
            return []
        if profile["lights"] and name not in self.accepted:
            mouse.write_lights(dev, profile["lights"])
        wrong = mouse.drift(state, profile)
        # If the hardware rounds a value it never matches exactly. Do not fight it forever.
        if wrong and self.accepted.get(name) != (state, profile["stages"], profile["hz"]):
            mouse.write(dev, profile, mouse.stage_to_keep(state))
            self.accepted[name] = (mouse.read(dev), profile["stages"], profile["hz"])
            return wrong
        self.accepted.setdefault(name, None)
        return []


def run():
    guard, last = Guard(), None
    while True:
        try:
            line, last = guard.tick(), None
        except (DaemonNotFound, mouse.NoMouse, mouse.Asleep, dbus.DBusException) as e:
            # Unplugged, or OpenRazer restarting: find the mice again next time.
            guard.serials = None
            line = f"Waiting for the mouse: {e or type(e).__name__}"
            if line == last:
                line = None
            else:
                last = line
        if line:
            print(line, flush=True)
        time.sleep(INTERVAL)
