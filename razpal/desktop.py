"""Makes the desktop pass the mouse through untouched: pointer speed 0, acceleration off.

KDE keeps this per mouse. GNOME and Cinnamon have one setting for all mice.
"""
import dbus

KWIN = "org.kde.KWin"
KWIN_DEVICE = "org.kde.KWin.InputDevice"
RAZER = 0x1532
SCHEMAS = {"org.gnome.Shell": ("GNOME", "org.gnome.desktop.peripherals.mouse"),
           "org.Cinnamon": ("Cinnamon", "org.cinnamon.desktop.peripherals.mouse")}


def _props(path):
    return dbus.Interface(dbus.SessionBus().get_object(KWIN, path, introspect=False), "org.freedesktop.DBus.Properties")


class Kde:
    name = "KDE"

    def _mice(self, pid):
        root = "/org/kde/KWin/InputDevice"
        for name in _props(root).Get("org.kde.KWin.InputDeviceManager", "devicesSysNames"):
            props = _props(f"{root}/{name}")
            info = props.GetAll(KWIN_DEVICE)
            if info["vendor"] == RAZER and info["product"] == pid and info["pointer"] and info["supportsPointerAcceleration"]:
                yield props, info

    def status(self, pid):
        """[(speed, acceleration_off)] for every pointer KDE lists for this mouse."""
        return [(float(i["pointerAcceleration"]), bool(i["pointerAccelerationProfileFlat"])) for _, i in self._mice(pid)]

    def neutralise(self, pid):
        """Returns True if something had to change. KWin applies it at once and saves it itself."""
        changed = False
        for props, info in self._mice(pid):
            if not info["pointerAccelerationProfileFlat"]:
                props.Set(KWIN_DEVICE, "pointerAccelerationProfileFlat", dbus.Boolean(True, variant_level=1))
                changed = True
            if abs(info["pointerAcceleration"]) > 0.001:
                props.Set(KWIN_DEVICE, "pointerAcceleration", dbus.Double(0.0, variant_level=1))
                changed = True
        return changed


class Gnome:
    def __init__(self, name, schema):
        from gi.repository import Gio  # only needed here, and it costs the background service memory
        self.name, self.gio = name, Gio
        self.settings = Gio.Settings.new(schema)

    def status(self, pid):
        return [(self.settings.get_double("speed"), self.settings.get_string("accel-profile") == "flat")]

    def neutralise(self, pid):
        speed, flat = self.status(pid)[0]
        if flat and abs(speed) < 0.001:
            return False
        self.settings.set_string("accel-profile", "flat")
        self.settings.set_double("speed", 0.0)
        self.gio.Settings.sync()
        return True


_gnome = {}


def current():
    """The desktop whose mouse settings RazPal can control, or None."""
    bus = dbus.SessionBus()
    if bus.name_has_owner(KWIN):
        return Kde()
    for owner, (name, schema) in SCHEMAS.items():
        if bus.name_has_owner(owner):
            if owner not in _gnome:
                _gnome[owner] = Gnome(name, schema)
            return _gnome[owner]
    return None
