"""Settings file and the "a test is running" marker shared by the window and the guard."""
import copy
import json
import os
from pathlib import Path

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "razpal" / "config.json"
PAUSE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"razpal-test-{os.getuid()}.pid"

# The usual order of the DPI light is the first five. It belongs to the firmware: we can only label it.
COLORS = {
    "red": "#ff4d4d",
    "green": "#3ddc6b",
    "blue": "#5b8cff",
    "cyan": "#2fd6e0",
    "yellow": "#ffd23e",
    "purple": "#b678ff",
    "white": "#f2f4f8",
}
ORDER = ["red", "green", "blue", "cyan", "yellow"]

DEFAULTS = {
    "mice": {},  # one profile per mouse model, keyed by USB product ID
    "neutral": True,  # keep the desktop's pointer speed at 0 and its acceleration off
    "game": "CS2",
    "sens": 1.0,
    "mode": "desktop",
    "result": None,
}


def _from_1_0(old):
    """RazPal 1.0 knew one mouse, the Viper 8KHz, and only KDE."""
    new = {k: old[k] for k in ("game", "sens", "mode") if k in old}
    new["neutral"] = old.get("kde", True)
    if old["stages"]:
        new["mice"] = {"0091": {"stages": old["stages"], "colors": old["colors"], "hz": old["hz"], "lights": old["logo"]}}
    if old.get("result"):
        new["result"] = old["result"] | {"mouse": "0091"}
    return new


def load():
    cfg = copy.deepcopy(DEFAULTS)
    try:
        saved = json.loads(CONFIG.read_text())
        cfg.update(_from_1_0(saved) if "stages" in saved else saved)
    except FileNotFoundError:
        pass
    except ValueError:
        # Keep the damaged file for inspection and start again from the mouse itself.
        CONFIG.replace(CONFIG.with_suffix(".broken"))
    return cfg


def save(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2))
    tmp.replace(CONFIG)


def pause():
    PAUSE.write_text(str(os.getpid()))


def resume():
    PAUSE.unlink(missing_ok=True)


def paused():
    """True while a live RazPal window is running a test. A crashed one does not count."""
    try:
        os.kill(int(PAUSE.read_text()), 0)
        return True
    except (FileNotFoundError, ValueError, ProcessLookupError):
        return False
