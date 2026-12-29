"""Reads and writes Razer mice through OpenRazer, the same driver Polychromatic uses.

Mice differ a lot. Newer ones store a list of DPI stages with a colour each. Older ones have one
DPI, a few have fixed DPI values, and the oldest cannot report a DPI at all.
"""
from collections import namedtuple

import dbus
from openrazer.client import DeviceManager

MIN_DPI = 100  # the driver clamps anything lower
MAX_STAGES = 5
EFFECTS = {"static": "static", "breathing": "breath_single", "reactive": "reactive", "spectrum": "spectrum"}

# dpi is None if the mouse cannot report it, hz likewise. stages holds the one DPI if there are no stages.
State = namedtuple("State", "dpi reported stages hz")


class NoMouse(Exception):
    pass


class Asleep(Exception):
    """A wireless mouse in power saving answers with zeros."""


def mice():
    found = [d for d in DeviceManager().devices if d.type == "mouse" and (d.has("dpi") or d.has("poll_rate"))]
    if not found:
        raise NoMouse("OpenRazer is running but reports no supported Razer mouse.")
    return found


def serials():
    """What is plugged in right now. Cheap, unlike mice()."""
    bus = dbus.SessionBus()
    if not bus.name_has_owner("org.razer"):
        DeviceManager()  # starts the daemon through D-Bus, or says it is missing
    return sorted(dbus.Interface(bus.get_object("org.razer", "/org/razer"), "razer.devices").getDevices())


def key(dev):
    return f"{dev._pid:04x}"


def rates(dev):
    if not dev.has("poll_rate"):
        return []
    return dev.supported_poll_rates if dev.has("supported_poll_rates") else [125, 500, 1000]


def tunable(dev):
    """True if any DPI can be set, which the sensitivity test needs."""
    return dev.has("dpi") and not dev.has("available_dpi")


def nearest(dev, dpi):
    return min(dev.available_dpi, key=lambda n: abs(n - dpi)) if dev.has("available_dpi") else dpi


def read(dev):
    dpi = dev.dpi if dev.has("dpi") else None
    hz = dev.poll_rate if dev.has("poll_rate") else None
    if (dpi and not dpi[0]) or hz == 0:
        raise Asleep("The mouse is asleep. Move it to wake it up.")
    if dpi and dev.has("available_dpi"):
        dpi = dpi[0], dpi[0]  # these report no separate vertical DPI
    if dev.has("dpi_stages"):
        reported, stages = dev.dpi_stages
    else:
        reported, stages = 1, [dpi] if dpi else []
    return State(dpi, reported, stages, hz)


def active(state):
    """Number (from 1) of the stage in use, or None if some program forced a DPI no stage has."""
    if 1 <= state.reported <= len(state.stages) and state.stages[state.reported - 1] == state.dpi:
        return state.reported
    return state.stages.index(state.dpi) + 1 if state.dpi in state.stages else None


def stage_to_keep(state):
    """The stage to write so that the speed stays as it is, or the closest thing to it."""
    return active(state) or state.reported


def adopt(state):
    """DPI list that keeps the mouse feeling exactly as it does right now."""
    if state.dpi is None:
        return []
    stages = [x for x, _ in state.stages][:MAX_STAGES] or [state.dpi[0]]
    if active(state) is None:  # write() then selects the reported stage, now with this DPI
        stages[min(max(state.reported, 1), len(stages)) - 1] = state.dpi[0]
    return stages


def drift(state, profile):
    """Names of the settings that no longer match RazPal. Pressing the DPI button is not drift."""
    want = [(n, n) for n in profile["stages"]]
    out = []
    if state.dpi and state.dpi not in want:
        out.append(f"DPI {state.dpi[0]}")
    if state.dpi and len(want) > 1 and state.stages != want:
        out.append("DPI stages")
    if state.hz != profile["hz"]:
        out.append(f"{state.hz} Hz")
    return out


def set_dpi(dev, dpi):
    dev.dpi = (dpi, 0 if dev.has("available_dpi") else dpi)


def write(dev, profile, stage):
    want = profile["stages"]
    if want:
        stage = min(max(stage, 1), len(want))
        if dev.has("dpi_stages"):
            dev.dpi_stages = (stage, [(n, n) for n in want])
        # OpenRazer only remembers this call. Without it the daemon forces its old DPI at next login.
        set_dpi(dev, want[stage - 1])
    if profile["hz"] and dev.poll_rate != profile["hz"]:
        dev.poll_rate = profile["hz"]


def settle(state, profile):
    """Older sensors round: ask for 800, get 794. Take over what the mouse really runs at."""
    got = [x for x, _ in state.stages]
    if state.dpi and len(got) == len(profile["stages"]) and all(abs(a - b) <= max(50, b * 0.03) for a, b in zip(got, profile["stages"])):
        profile["stages"][:] = got


def _zones(dev):
    """(light, capability prefix) for every light on the mouse, whole-mouse lighting included."""
    out = [(dev.fx, "")] if any(dev.fx.has(c) for c in EFFECTS.values()) else []
    for name, attr in (("logo", "logo"), ("scroll", "scroll_wheel"), ("left", "left"), ("right", "right"), ("backlight", "backlight")):
        if dev.fx.has(name):
            out.append((getattr(dev.fx.misc, attr), name + "_"))
    return out


def effects(dev):
    """Effects at least one light on this mouse can show. Empty if it has no lights."""
    zones = _zones(dev)
    if not zones:
        return []
    return ([e for e, cap in EFFECTS.items() if any(dev.fx.has(p + cap) for _, p in zones)] or ["on"]) + ["off"]


def write_lights(dev, lights):
    effect, rgb = lights["effect"], lights["color"]
    for fx, prefix in _zones(dev):
        def has(cap):
            return dev.fx.has(prefix + cap)

        dims = has("brightness") if prefix else dev.has("brightness")
        target = fx if prefix else dev  # whole-mouse brightness sits on the device
        if effect == "off":
            if has("none"):
                fx.none()
            elif has("active"):
                fx.active = False
            elif dims:
                target.brightness = 0
            continue
        if has("active"):
            fx.active = True
        if effect in EFFECTS and has(EFFECTS[effect]):
            args = () if effect == "spectrum" else (*rgb, 2) if effect == "reactive" else rgb
            getattr(fx, EFFECTS[effect])(*args)
        if dims:
            target.brightness = lights["brightness"]
