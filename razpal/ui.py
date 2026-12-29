"""The RazPal window."""
import grp
import math
import os
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

import dbus
from openrazer.client import DaemonNotFound
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QMenu, QPushButton, QSlider, QSpinBox, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import config, desktop, mouse, raw, trials
from .arena import Arena

UNIT = "razpal-guard.service"
TICK, ARROW = (Path(__file__).with_name(n).as_posix() for n in ("tick.svg", "arrow.svg"))
BG, SURFACE, LINE, INK, MUTED = "#1f232b", "#292e38", "#3a4150", "#eef0f4", "#a3acbb"
ERRORS = (DaemonNotFound, mouse.NoMouse, mouse.Asleep, dbus.DBusException, OSError)
# Arch renamed OpenRazer's group, Debian and Ubuntu use the original one.
GROUP = "openrazer" if any(g.gr_name == "openrazer" for g in grp.getgrall()) else "plugdev"
JOIN = f"In a terminal:  sudo gpasswd -a $USER {GROUP}  then restart the PC."
NEUTRAL = "#8fa3c8"  # accent while no DPI colour is lit

STYLE = """
QWidget {{ background: {bg}; color: {ink}; font-size: 10.5pt; }}
QLabel, QCheckBox {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 19pt; font-weight: 600; }}
QLabel[role="head"] {{ font-size: 12.5pt; font-weight: 600; }}
QLabel[role="muted"] {{ color: {muted}; }}
QLabel[role="error"] {{ background: #4a2a2a; padding: 10px 14px; border-radius: 4px; }}
QFrame#nav {{ background: {surface}; }}
QFrame#nav QPushButton {{ background: transparent; border: none; border-left: 3px solid transparent; border-radius: 0; text-align: left; padding: 10px 18px; }}
QFrame#nav QPushButton:checked {{ border-left-color: {accent}; background: {bg}; color: {ink}; font-weight: 600; }}
QFrame#row {{ background: transparent; border-bottom: 1px solid {line}; }}
QFrame#row[on="true"] {{ background: {surface}; border-bottom: 1px solid {accent}; }}
QFrame#row QWidget {{ background: transparent; }}
QPushButton, QToolButton, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {surface}; border: 1px solid {line}; border-radius: 4px; padding: 6px 12px; }}
QFrame#row QToolButton {{ border: none; padding: 6px 26px 6px 4px; text-align: left; }}
QFrame#row QToolButton::menu-button {{ border: none; width: 20px; }}
QFrame#row QSpinBox {{ background: {bg}; }}
QPushButton:hover, QToolButton:hover, QComboBox:hover {{ border-color: {muted}; }}
QPushButton:focus, QToolButton:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {ink}; }}
QPushButton:checked {{ background: {accent}; color: #14161a; border-color: {accent}; font-weight: 600; }}
QPushButton[main="true"] {{ background: {accent}; color: #14161a; border-color: {accent}; font-weight: 600; padding: 9px 20px; }}
QPushButton:disabled, QPushButton[main="true"]:disabled {{ background: {surface}; border-color: {line}; color: #8791a3; }}
QSlider {{ background: transparent; min-height: 24px; }}
QSlider::groove:horizontal {{ height: 4px; background: {line}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {ink}; }}
QSlider::handle:horizontal:focus {{ border: 2px solid {accent}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url({arrow}); width: 12px; height: 12px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {muted}; border-radius: 3px; background: {surface}; }}
QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent}; image: url({tick}); }}
QCheckBox:focus {{ text-decoration: underline; }}
QMenu {{ background: {surface}; border: 1px solid {line}; }}
QMenu::item:selected {{ background: {line}; }}
"""


def label(text, role=None, wrap=False):
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


def swatch(color, size=16):
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(2, 2, size * 2 - 4, size * 2 - 4)
    p.end()
    return QIcon(pix)


def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=10)


# Scrolling the page must never change the DPI by accident.
class Slider(QSlider):
    def wheelEvent(self, e):
        e.ignore()


class Spin(QSpinBox):
    def wheelEvent(self, e):
        e.ignore()


class Picture(QWidget):
    """The mouse with its DPI light, drawn in the colour that is lit right now."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(190, 310)
        self.color = None
        self.under = True

    def show_mouse(self, name, color):
        # Vipers and the DeathAdder V3 have the DPI button underneath, the others behind the wheel.
        under = "Viper" in name and "Mini" not in name or "DeathAdder V3" in name
        if (color, under) != (self.color, self.under):
            self.color, self.under = color, under
            self.setAccessibleDescription(f"DPI light colour {color}")
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        body = QPainterPath(QPointF(w * 0.5, 8))
        body.cubicTo(w * 0.80, 6, w * 0.90, 26, w * 0.88, h * 0.28)
        body.cubicTo(w * 0.80, h * 0.46, w * 0.84, h * 0.56, w * 0.93, h * 0.72)
        body.cubicTo(w * 0.97, h * 0.90, w * 0.76, h - 8, w * 0.5, h - 8)
        body.cubicTo(w * 0.24, h - 8, w * 0.03, h * 0.90, w * 0.07, h * 0.72)
        body.cubicTo(w * 0.16, h * 0.56, w * 0.20, h * 0.46, w * 0.12, h * 0.28)
        body.cubicTo(w * 0.10, 26, w * 0.20, 6, w * 0.5, 8)
        p.setPen(QPen(QColor("#4a5263"), 1.5))
        p.setBrush(QColor("#2f3541"))
        p.drawPath(body)
        (self._bottom if self.under else self._top)(p, w, h)

    def _light(self, p, at):
        p.setBrush(QColor("#191c22"))
        if self.color:
            c = QColor(self.color)
            glow = QRadialGradient(at, 62)
            for stop, alpha in ((0, 190), (0.25, 95), (1, 0)):
                g = QColor(c)
                g.setAlpha(alpha)
                glow.setColorAt(stop, g)
            p.setBrush(glow)
            p.drawEllipse(at, 62, 62)
            p.setBrush(c)

    def _top(self, p, w, h):
        p.drawLine(QPointF(w / 2, 9), QPointF(w / 2, h * 0.4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#191c22"))
        p.drawRoundedRect(QRectF(w / 2 - 8, h * 0.12, 16, 46), 8, 8)
        at = QPointF(w / 2, h * 0.36)
        self._light(p, at)
        p.drawRoundedRect(QRectF(at.x() - 6, at.y() - 13, 12, 26), 6, 6)

    def _bottom(self, p, w, h):
        # glide feet
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#cfd4dd"))
        p.drawRoundedRect(QRectF(w * 0.29, 22, w * 0.42, 15), 7, 7)
        p.drawRoundedRect(QRectF(w * 0.24, h - 48, w * 0.52, 22), 11, 11)
        # sensor
        p.setBrush(QColor("#191c22"))
        p.drawEllipse(QPointF(w / 2, h * 0.49), 21, 21)
        p.setBrush(QColor("#0e1013"))
        p.drawRoundedRect(QRectF(w / 2 - 7, h * 0.49 - 10, 14, 20), 6, 6)
        # DPI button and its light
        p.setBrush(QColor("#191c22"))
        p.drawRoundedRect(QRectF(w / 2 - 15, h * 0.69, 30, 13), 6, 6)
        at = QPointF(w / 2, h * 0.63)
        self._light(p, at)
        p.drawEllipse(at, 5.5, 5.5)


class Row(QFrame):
    """One colour and the DPI it stands for."""
    changed = pyqtSignal(int)
    chosen = pyqtSignal()
    renamed = pyqtSignal(str)
    TOP = 6400  # the slider stops here for fine control; the number box goes to the sensor's limit

    def __init__(self, limit):
        super().__init__(objectName="row")
        self.name = QToolButton()
        self.name.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.name.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.name.setFixedWidth(130)
        self.name.setToolTip("Click to switch the mouse to this colour")
        self.name.clicked.connect(self.chosen)
        menu = QMenu(self.name)
        menu.addSection("My mouse shows another colour here")
        for c, code in config.COLORS.items():
            act = QAction(swatch(code), c.capitalize(), menu)
            act.triggered.connect(lambda _=False, c=c: self.renamed.emit(c))
            menu.addAction(act)
        self.name.setMenu(menu)
        self.slider = Slider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, self._pos(min(self.TOP, limit)))
        self.slider.setTracking(False)
        self.spin = Spin()
        self.spin.setRange(mouse.MIN_DPI, limit)
        self.spin.setSingleStep(10)
        self.spin.setSuffix(" DPI")
        self.spin.setKeyboardTracking(False)
        self.spin.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)  # arrow keys still step by 10
        self.spin.setFixedWidth(110)
        self.slider.sliderMoved.connect(lambda v: self._quiet(self.spin, self._dpi(v)))
        self.slider.valueChanged.connect(lambda v: self.spin.setValue(self._dpi(v)))
        self.spin.valueChanged.connect(self._emit)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(14)
        for w in (self.name, self.slider, self.spin):
            lay.addWidget(w)
        self.sent = None

    @staticmethod
    def _pos(dpi):
        return round(math.log2(dpi / mouse.MIN_DPI) * 100)

    @staticmethod
    def _dpi(pos):
        return round(mouse.MIN_DPI * 2 ** (pos / 100) / 10) * 10

    @staticmethod
    def _quiet(widget, value):
        widget.blockSignals(True)
        widget.setValue(value)
        widget.blockSignals(False)

    def _emit(self, dpi):
        self._quiet(self.slider, min(self._pos(dpi), self.slider.maximum()))
        if dpi != self.sent:
            self.sent = dpi
            self.changed.emit(dpi)

    def fill(self, color, dpi, on):
        """color is None for a mouse that has one DPI and no light for it."""
        self.name.setVisible(bool(color))
        if color:
            self.name.setText(" " + color.capitalize())
            self.name.setIcon(swatch(config.COLORS[color]))
            self.slider.setStyleSheet(f"QSlider::sub-page:horizontal {{ background: {config.COLORS[color]}; }}")
        color = color or "Mouse"
        self.spin.setAccessibleName(f"{color} DPI")
        self.slider.setAccessibleName(f"{color} DPI slider")
        if dpi != self.sent:
            self.sent = dpi
            self._quiet(self.spin, dpi)
            self._quiet(self.slider, min(self._pos(dpi), self.slider.maximum()))
        if self.property("on") != on:
            self.setProperty("on", on)
            self.style().unpolish(self)
            self.style().polish(self)


class Curve(QWidget):
    """Every tested round as a dot, the fitted curve, and the range the best DPI lies in."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(230)
        self.r = None

    def show_result(self, r):
        self.r = r
        self.setAccessibleDescription(f"Best DPI {r['best']}, likely between {r['low']} and {r['high']}")
        self.update()

    def paintEvent(self, _):
        if not self.r:
            return
        r, p = self.r, QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        a, b, c = r["coef"]
        curve = lambda dpi: a + b * math.log2(dpi / r["current"]) + c * math.log2(dpi / r["current"]) ** 2
        dpis = [q[0] for q in r["points"]] + [r["low"], r["high"], r["best"]]
        lo, hi = math.log2(min(dpis)) - 0.12, math.log2(max(dpis)) + 0.12
        xs = [2 ** (lo + (hi - lo) * i / 80) for i in range(81)]
        ys = [curve(x) for x in xs] + [q[1] for q in r["points"]]
        y0, y1 = min(ys), max(ys)
        pad = (y1 - y0) * 0.1 or 0.01
        area = QRectF(self.rect()).adjusted(4, 26, -4, -26)
        X = lambda dpi: area.left() + (math.log2(dpi) - lo) / (hi - lo) * area.width()
        Y = lambda v: area.bottom() - (v - y0 + pad) / (y1 - y0 + 2 * pad) * area.height()
        band = QColor(INK)
        band.setAlpha(26)
        p.fillRect(QRectF(QPointF(X(r["low"]), area.top()), QPointF(X(r["high"]), area.bottom())), band)
        p.setPen(QPen(QColor(LINE), 1))
        p.drawLine(area.bottomLeft(), area.bottomRight())
        path = QPainterPath(QPointF(X(xs[0]), Y(curve(xs[0]))))
        for x in xs[1:]:
            path.lineTo(X(x), Y(curve(x)))
        p.setPen(QPen(QColor(INK), 2))
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(MUTED))
        for dpi, v, _ in r["points"]:
            p.drawEllipse(QPointF(X(dpi), Y(v)), 4, 4)
        p.setBrush(QColor("#ff9a3d"))
        p.drawEllipse(QPointF(X(r["best"]), Y(curve(r["best"]))), 7, 7)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(area.left(), 0, area.width(), 22), Qt.AlignmentFlag.AlignLeft, "Better aim is higher. Shaded: where your best DPI most likely is.")
        # Axis labels: skip one that would touch a label already drawn.
        taken = []
        for dpi, text, color in ((r["best"], str(r["best"]), "#ff9a3d"), (r["current"], f"now {r['current']}", INK),
                                 (2 ** (lo + 0.12), str(round(2 ** (lo + 0.12))), MUTED), (2 ** (hi - 0.12), str(round(2 ** (hi - 0.12))), MUTED)):
            x = min(max(X(dpi), area.left() + 35), area.right() - 35)
            if all(abs(x - t) > 72 for t in taken):
                taken.append(x)
                p.setPen(QColor(color))
                p.drawText(QRectF(x - 60, area.bottom() + 5, 120, 20), Qt.AlignmentFlag.AlignHCenter, text)


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("RazPal")
        self.resize(940, 700)
        self.cfg, self.dev, self.raw, self.arena, self.state = config.load(), None, None, None, None
        self.devs, self.wanted, self.ticks = [], None, 0
        self.accent, self.peak = None, 0

        self.pages = QStackedWidget()
        nav = QFrame(objectName="nav")
        nav.setFixedWidth(180)
        side = QVBoxLayout(nav)
        side.setContentsMargins(0, 22, 0, 18)
        side.setSpacing(2)
        group = QButtonGroup(self)
        for i, (name, build) in enumerate((("Mouse", self._mouse_page), ("Find my DPI", self._test_page),
                                           ("Lights", self._light_page), ("Overrule", self._guard_page))):
            b = QPushButton(name, checkable=True, checked=i == 0)
            b.clicked.connect(lambda _=False, i=i: self._open(i))
            group.addButton(b)
            side.addWidget(b)
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(34, 26, 34, 22)
            lay.setSpacing(12)
            build(lay)
            lay.addStretch()
            self.pages.addWidget(page)
        side.addStretch()
        self.pick = QComboBox()  # only with several mice
        self.pick.setAccessibleName("Mouse")
        self.pick.activated.connect(self._pick_mouse)
        self.pick.hide()
        side.addWidget(self.pick)

        self.error = label("", "error", True)
        self.error.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.error.hide()
        body = QVBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.error)
        body.addWidget(self.pages)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(nav)
        root.addLayout(body)
        self._paint_accent(NEUTRAL)

        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def _open(self, i):
        self.pages.setCurrentIndex(i)
        if i == 3:
            self._show_guard()

    def _paint_accent(self, color):
        if color != self.accent:
            self.accent = color
            self.setStyleSheet(STYLE.format(bg=BG, surface=SURFACE, line=LINE, ink=INK, muted=MUTED, accent=color, tick=TICK, arrow=ARROW))

    # --- pages ------------------------------------------------------------------------

    def _mouse_page(self, lay):
        top = QHBoxLayout()
        top.setSpacing(34)
        self.picture = Picture()
        top.addWidget(self.picture)
        info = QVBoxLayout()
        info.setSpacing(6)
        self.now = label("Looking for your mouse", "title", True)
        self.now_more = label("", "muted", True)
        info.addStretch()
        info.addWidget(self.now)
        info.addWidget(self.now_more)
        info.addSpacing(18)
        self.hz_head = label("Polling rate", "head")
        info.addWidget(self.hz_head)
        self.hz_box = QHBoxLayout()
        self.hz_box.setSpacing(6)
        self.hz_group = QButtonGroup(self)
        info.addLayout(self.hz_box)
        self.hz_live = label("", "muted", True)
        info.addWidget(self.hz_live)
        info.addStretch()
        top.addLayout(info, 1)
        lay.addLayout(top)
        head = QHBoxLayout()
        self.table_head = label("", "head")
        head.addWidget(self.table_head)
        head.addStretch()
        self.fewer, self.more = QPushButton("Remove last"), QPushButton("Add colour")
        self.fewer.clicked.connect(lambda: self._resize_table(-1))
        self.more.clicked.connect(lambda: self._resize_table(1))
        head.addWidget(self.fewer)
        head.addWidget(self.more)
        lay.addLayout(head)
        self.rows = []
        self.table = QVBoxLayout()
        self.table.setSpacing(0)
        lay.addLayout(self.table)

    def _test_page(self, lay):
        lay.addWidget(label("Find my DPI", "title"))
        lay.addWidget(label("Swipe, flick, precision and tracking tests at nine speeds you cannot see. About 6 minutes. "
                            "Your mouse really runs at each DPI, then goes back to your settings.", "muted", True))
        row = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem("Desktop pointer", "desktop")
        self.mode.addItem("FPS aim", "fps")
        self.mode.setCurrentIndex(self.mode.findData(self.cfg["mode"]))
        self.game = QComboBox()
        self.game.addItems(list(trials.YAW))
        self.game.setCurrentText(self.cfg["game"])
        self.sens = QDoubleSpinBox(decimals=3, minimum=0.01, maximum=100, singleStep=0.05, value=self.cfg["sens"])
        self.sens.setPrefix("in-game sensitivity ")
        self.sens.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.start = start = QPushButton("Start the test")
        start.setProperty("main", True)
        start.clicked.connect(self.start_test)
        for w in (self.mode, self.game, self.sens):
            row.addWidget(w)
        row.addStretch()
        row.addWidget(start)
        lay.addLayout(row)
        self.test_note = label("This mouse only has fixed DPI values, or none that OpenRazer can set. There is nothing to tune.", "muted", True)
        self.test_note.hide()
        lay.addWidget(self.test_note)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self._mode_changed()
        lay.addSpacing(10)
        self.res_box = QWidget()
        box = QVBoxLayout(self.res_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)
        self.res_head, self.res_text = label("", "title", True), label("", None, True)
        self.curve = Curve()
        apply_row = QHBoxLayout()
        self.apply_to = QComboBox()
        self.apply = QPushButton()
        self.apply.setProperty("main", True)
        self.apply.clicked.connect(self.apply_result)
        self.applied = label("", "muted")
        self.apply_label = label("Put it on")
        for w in (self.apply_label, self.apply_to, self.apply, self.applied):
            apply_row.addWidget(w)
        apply_row.addStretch()
        for w in (self.res_head, self.res_text, self.curve):
            box.addWidget(w)
        box.addLayout(apply_row)
        lay.addWidget(self.res_box)
        self.res_box.hide()

    def _mode_changed(self):
        fps = self.mode.currentData() == "fps"
        self.game.setVisible(fps)
        self.sens.setVisible(fps)

    def _light_page(self, lay):
        lay.addWidget(label("Lights", "title"))
        self.light_note = label("", "muted", True)
        lay.addWidget(self.light_note)
        self.light_box = QWidget()
        box = QVBoxLayout(self.light_box)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        row = QHBoxLayout()
        self.light_group = QButtonGroup(self)
        for name in (*mouse.EFFECTS, "on", "off"):
            b = QPushButton(name.capitalize(), checkable=True)
            b.clicked.connect(self._save_lights)
            b.setObjectName(name)
            self.light_group.addButton(b)
            row.addWidget(b)
        row.addStretch()
        box.addLayout(row)
        row = QHBoxLayout()
        self.light_pick = QPushButton("Colour")
        self.light_pick.clicked.connect(self._pick_light)
        self.light_level = Slider(Qt.Orientation.Horizontal)
        self.light_level.setRange(5, 100)
        self.light_level.setTracking(False)
        self.light_level.setAccessibleName("Brightness")
        self.light_level.valueChanged.connect(self._save_lights)
        row.addWidget(self.light_pick)
        row.addSpacing(16)
        row.addWidget(label("Brightness"))
        row.addWidget(self.light_level, 1)
        box.addLayout(row)
        lay.addWidget(self.light_box)

    def _fill_lights(self):
        """Shows what this mouse can do and what was saved for it."""
        can, saved = mouse.effects(self.dev), self.profile["lights"] or {}
        self.light_box.setVisible(bool(can))
        self.light_note.setText("The logo and wheel lights. They do not show the DPI. RazPal leaves them alone until you pick something here. "
                                "OpenRGB can set them too, and the last program to do so wins." if can else "OpenRazer reports no lights on this mouse.")
        self.light_group.setExclusive(False)
        for b in self.light_group.buttons():
            b.setVisible(b.objectName() in can)
            b.setChecked(b.objectName() == saved.get("effect"))
        self.light_group.setExclusive(True)
        self.light_rgb = saved.get("color", [47, 214, 224])
        self.light_pick.setIcon(swatch(QColor(*self.light_rgb)))
        self.light_level.blockSignals(True)
        self.light_level.setValue(saved.get("brightness", 100))
        self.light_level.blockSignals(False)

    def _guard_page(self, lay):
        lay.addWidget(label("Overrule", "title"))
        lay.addWidget(label("What keeps other programs from changing your mouse.", "muted", True))
        self.guard_on = QCheckBox("Keep my settings, also with this window closed and after a restart")
        self.guard_on.clicked.connect(self._toggle_guard)
        lay.addWidget(self.guard_on)
        lay.addWidget(label("A small background service checks every 3 seconds. If Polychromatic, OpenRazer or your desktop changed the DPI "
                            "or polling rate, it puts yours back. The DPI button on the mouse keeps working.", "muted", True))
        self.neutral_on = QCheckBox("Neutral desktop mouse settings: pointer speed 0, acceleration off", checked=self.cfg["neutral"])
        self.neutral_on.clicked.connect(self._toggle_neutral)
        lay.addSpacing(8)
        lay.addWidget(self.neutral_on)
        lay.addWidget(label("Desktops have acceleration on by default, which distorts every DPI. Neutral means the desktop changes nothing. "
                            "On KDE this affects your Razer mouse only. On GNOME and Cinnamon it affects every mouse, but not touchpads.", "muted", True))
        lay.addSpacing(16)
        lay.addWidget(label("Status", "head"))
        self.status = QGridLayout()
        self.status.setHorizontalSpacing(24)
        self.status.setVerticalSpacing(8)
        self.status.setColumnStretch(1, 1)
        self.status_rows = {}
        for i, name in enumerate(("Mouse", "Raw movement", "Desktop", "Background service", "Polychromatic")):
            self.status.addWidget(label(name, "muted"), i, 0, Qt.AlignmentFlag.AlignTop)
            self.status_rows[name] = label("", None, True)
            self.status_rows[name].setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.status.addWidget(self.status_rows[name], i, 1)
        lay.addLayout(self.status)

    # --- mouse ------------------------------------------------------------------------

    def _say(self, text):
        self.error.setText(text)
        self.error.show()

    def _fail(self, e):
        if isinstance(e, mouse.Asleep) and self.dev:
            return self._say(str(e))
        self.dev = self.state = None
        if isinstance(e, DaemonNotFound):
            self._say("OpenRazer is not running. In a terminal:  systemctl --user enable --now openrazer-daemon  "
                      f"If that fails, you may not be in the {GROUP} group. {JOIN}")
        elif isinstance(e, mouse.NoMouse):
            self._say(f"{e} Check the cable or receiver, and that you are in the {GROUP} group. {JOIN}")
        else:
            self._say(f"The mouse did not answer: {e}")

    def _connect(self):
        self.serials, self.devs = mouse.serials(), mouse.mice()
        self.dev = next((d for d in self.devs if d.serial == self.wanted), self.devs[0])
        self.pick.clear()
        self.pick.addItems([d.name.removeprefix("Razer ") for d in self.devs])
        self.pick.setCurrentIndex(self.devs.index(self.dev))
        self.pick.setVisible(len(self.devs) > 1)
        state, key, first = mouse.read(self.dev), mouse.key(self.dev), not self.cfg["mice"]
        if key not in self.cfg["mice"]:
            self.cfg["mice"][key] = {"stages": mouse.adopt(state), "colors": list(config.ORDER), "hz": state.hz, "lights": None}
            config.save(self.cfg)
            mouse.write(self.dev, self.cfg["mice"][key], mouse.stage_to_keep(state))
            if first and not systemctl("cat", UNIT).returncode:
                systemctl("enable", "--now", UNIT)
        self.profile = self.cfg["mice"][key]
        self.peak = 0
        for w in self.hz_group.buttons():
            self.hz_group.removeButton(w)
            w.hide()  # deleteLater alone would leave it in the layout for a moment and widen the window
            w.deleteLater()
        for hz in mouse.rates(self.dev):
            b = QPushButton(f"{hz}", checkable=True)
            b.setProperty("hz", hz)
            b.setStyleSheet("padding: 6px 9px;")
            b.setAccessibleName(f"{hz} hertz")
            b.clicked.connect(lambda _=False, hz=hz: self._change(hz=hz))
            self.hz_group.addButton(b)
            self.hz_box.addWidget(b)
        self.hz_head.setVisible(self.dev.has("poll_rate"))
        while self.rows:  # limits differ from mouse to mouse
            self.rows[-1].hide()
            self.rows.pop().deleteLater()
        staged = self.dev.has("dpi_stages")
        self.table_head.setText("Colours and their DPI" if staged else "DPI" if self.profile["stages"] else "")
        self.fewer.setVisible(staged)
        self.more.setVisible(staged)
        self.start.setEnabled(mouse.tunable(self.dev))
        self.test_note.setVisible(not mouse.tunable(self.dev))
        self._listen()
        self._fill_lights()
        self._show_result()
        desk = desktop.current() if self.cfg["neutral"] else None
        if desk:
            desk.neutralise(self.dev._pid)

    def _pick_mouse(self, i):
        self.wanted = self.devs[i].serial
        self.dev = None
        self.refresh()
        self._open(self.pages.currentIndex())

    def _listen(self):
        self.raw_problem = ""
        path = raw.find(self.dev._pid)
        if self.raw and self.raw.is_alive():
            if self.raw.path == path:
                return
            self.raw.stop()
        try:
            if not path:
                raise OSError("the mouse has no input device")
            self.raw = raw.RawMouse(path)
            self.raw.start()
        except OSError as e:
            self.raw = None
            self.raw_problem = f"Cannot read raw movement: {JOIN if isinstance(e, PermissionError) else e}"

    def refresh(self):
        if self.arena or not (self.isVisible() or self.state is None):
            return
        self.ticks += 1
        if self.dev and self.dev.has("battery") and self.ticks % 6:
            return  # ask wireless mice less often, to spare their battery
        try:
            if self.dev is None or self.ticks % 12 == 0 and mouse.serials() != self.serials:
                self._connect()
            self.state = mouse.read(self.dev)
        except ERRORS as e:
            return self._fail(e)
        self.error.hide()
        self._show()

    def _show(self):
        stages, colors, staged = self.profile["stages"], self.profile["colors"], self.dev.has("dpi_stages")
        while len(self.rows) < len(stages):
            i, row = len(self.rows), Row(self.dev.max_dpi)
            row.changed.connect(lambda v, i=i: self._change(stage=i, dpi=v))
            row.chosen.connect(lambda i=i: self._change(use=i + 1))
            row.renamed.connect(lambda c, i=i: self._rename(i, c))
            self.rows.append(row)
            self.table.addWidget(row)
        while len(self.rows) > len(stages):
            self.rows[-1].hide()
            self.rows.pop().deleteLater()
        dpi = self.state.dpi[0] if self.state.dpi else None
        on = mouse.active(self.state) if self.state.dpi in [(n, n) for n in stages] else None
        for i, row in enumerate(self.rows):
            row.fill(colors[i] if staged else None, stages[i], on == i + 1)
        self.fewer.setEnabled(len(self.rows) > 1)
        self.more.setEnabled(len(self.rows) < mouse.MAX_STAGES)
        color = colors[on - 1] if staged and on and on <= len(colors) else None
        self.picture.show_mouse(self.dev.name, config.COLORS.get(color))
        self._paint_accent(config.COLORS.get(color, NEUTRAL))
        if dpi is None:
            self.now.setText(self.dev.name)
            self.now_more.setText("This mouse does not let OpenRazer read or set its DPI. Polling rate and lights still work.")
        elif color:
            self.now.setText(f"{color.capitalize()} is {dpi} DPI")
            self.now_more.setText("Press the DPI button on the mouse to see the next colour here." if len(self.rows) > 1
                                  else "Only one colour is set, so the DPI button on the mouse changes nothing.")
        elif on:
            self.now.setText(f"{dpi} DPI")
            self.now_more.setText("This mouse has one DPI and no colours for it.")
        else:
            self.now.setText(f"{dpi} DPI, set by another program")
            self.now_more.setText("RazPal puts yours back if \"Keep my settings\" is on under Overrule.")
        for b in self.hz_group.buttons():
            b.setChecked(b.property("hz") == self.state.hz)
        rate = self.raw.rate() if self.raw and self.raw.is_alive() else None
        if rate:
            self.peak = max(self.peak, rate)
        text = f"Set to {self.state.hz} Hz. " if self.state.hz else ""
        text += self.raw_problem or (f"Measured {self.peak:.0f} reports a second." if self.peak else "Move the mouse fast to measure the real rate.")
        if (self.state.hz or 0) >= 2000:
            text += " High rates cost processor time. If games stutter, choose 1000 or 500."
        self.hz_live.setText(text)

    def _change(self, stage=None, dpi=None, hz=None, use=None):
        """Saves first, then writes to the mouse, so the guard never undoes a change made here."""
        if self.state is None:
            return
        if stage is not None:
            self.profile["stages"][stage] = mouse.nearest(self.dev, dpi)
        if hz:
            self.profile["hz"], self.peak = hz, 0
            if self.raw:
                with self.raw.lock:
                    self.raw.stamps.clear()
        config.save(self.cfg)
        try:
            mouse.write(self.dev, self.profile, use or mouse.stage_to_keep(self.state))
            self.state = mouse.read(self.dev)
        except ERRORS as e:
            return self._fail(e)
        mouse.settle(self.state, self.profile)
        config.save(self.cfg)
        self._show()

    def _resize_table(self, by):
        if self.state is None:
            return
        st = self.profile["stages"]
        if by > 0:
            st.append(min(st[-1] * 2, self.dev.max_dpi))
        else:
            st.pop()
        self._change()

    def _rename(self, i, color):
        # Two rows with the same name would be useless: swap them.
        c = self.profile["colors"]
        if color in c:
            c[c.index(color)] = c[i]
        c[i] = color
        config.save(self.cfg)
        self._show()

    # --- lights -----------------------------------------------------------------------

    def _pick_light(self):
        c = QColorDialog.getColor(QColor(*self.light_rgb), self, "Light colour")
        if c.isValid():
            self.light_rgb = [c.red(), c.green(), c.blue()]
            self.light_pick.setIcon(swatch(c))
            self._save_lights()

    def _save_lights(self):
        chosen = self.light_group.checkedButton()
        if not chosen or self.dev is None:
            return
        self.profile["lights"] = {"effect": chosen.objectName(), "color": self.light_rgb, "brightness": self.light_level.value()}
        config.save(self.cfg)
        try:
            mouse.write_lights(self.dev, self.profile["lights"])
        except ERRORS as e:
            self._fail(e)

    # --- overrule ---------------------------------------------------------------------

    def _show_guard(self):
        on = systemctl("is-active", UNIT).stdout.strip() == "active"
        self.guard_on.setChecked(on)
        s = self.status_rows
        s["Mouse"].setText(f"{self.dev.name}, firmware {self.dev.firmware_version}" if self.dev else "Not found")
        s["Raw movement"].setText((self.raw_problem or "Readable") if self.dev else "")
        try:
            desk = desktop.current()
            pointers = desk.status(self.dev._pid) if self.dev and desk else []
            s["Desktop"].setText("RazPal can control the pointer settings of KDE, GNOME and Cinnamon only. "
                                 "Turn acceleration off yourself in your desktop's mouse settings." if desk is None else
                                 f"{desk.name} does not list this mouse" if not pointers else
                                 f"{desk.name}: " + ", ".join(f"speed {v:.2f}, acceleration {'off' if flat else 'on'}" for v, flat in pointers))
        except dbus.DBusException as e:
            s["Desktop"].setText(f"Your desktop did not answer: {e}")
        s["Background service"].setText("Running" if on else "Off. RazPal cannot overrule anything while its window is closed.")
        s["Polychromatic"].setText("Installed. It can stay: anything it sets for DPI or polling rate gets replaced by yours."
                                   if shutil.which("polychromatic-controller") else "Not installed. RazPal does not need it.")

    def _toggle_guard(self, on):
        r = systemctl("enable" if on else "disable", "--now", UNIT)
        self._show_guard()
        if r.returncode:
            self.status_rows["Background service"].setText(f"Could not change it: {r.stderr.strip()}")

    def _toggle_neutral(self, on):
        self.cfg["neutral"] = on
        config.save(self.cfg)
        if on and self.dev:
            try:
                desk = desktop.current()
                if desk:
                    desk.neutralise(self.dev._pid)
            except dbus.DBusException as e:
                self._fail(e)
        self._show_guard()

    # --- test -------------------------------------------------------------------------

    def start_test(self):
        if self.dev is None or self.state is None:
            return
        self._listen()
        if self.raw is None:
            self._say(self.raw_problem)
            self.timer.stop()  # keep the message readable
            QTimer.singleShot(12000, self.timer.start)
            return
        self.cfg.update(mode=self.mode.currentData(), game=self.game.currentText(), sens=self.sens.value())
        config.save(self.cfg)
        self.before = mouse.stage_to_keep(self.state)
        config.pause()
        game, sens = self.cfg["game"], self.cfg["sens"]
        # Wayland moves the pointer in scaled pixels, X11 in physical ones.
        gain = 1.0 if os.environ.get("WAYLAND_DISPLAY") else 1 / self.devicePixelRatioF()
        world = (lambda w, h: trials.World.game(game, sens)) if self.cfg["mode"] == "fps" else (lambda w, h: trials.World.desktop(w, h, gain))
        self.arena = Arena(self.dev, self.raw, world)
        self.arena.done.connect(self._test_done, Qt.ConnectionType.QueuedConnection)
        self.arena.stopped.connect(self._test_stopped, Qt.ConnectionType.QueuedConnection)
        self.arena.showFullScreen()

    def _leave_test(self):
        """Always runs after a test: free the mouse, restore the saved DPI, wake the guard."""
        arena, self.arena = self.arena, None
        try:
            if self.raw.is_alive():
                self.raw.grab(False)
            mouse.write(self.dev, self.profile, self.before)
            self.state = mouse.read(self.dev)
            self._show()
        except ERRORS as e:
            self._fail(e)
        finally:
            config.resume()
            arena.hide()
            arena.deleteLater()

    def _test_stopped(self, why):
        if not self.arena:
            return
        self._leave_test()
        if why:
            self._say(why)

    def _test_done(self, result):
        result.update(mode=self.cfg["mode"], game=self.cfg["game"], sens=self.cfg["sens"], slot=self.before - 1, mouse=mouse.key(self.dev))
        self.cfg["result"] = result
        config.save(self.cfg)
        self._leave_test()
        self._show_result()

    def _show_result(self):
        r = self.cfg["result"]
        if self.dev is None or not r or r["mouse"] != mouse.key(self.dev):
            return self.res_box.hide()
        self.res_box.show()
        fps = r["mode"] == "fps"
        if r["keep"] and not r.get("edge"):
            self.res_head.setText(f"Keep {r['current']} DPI")
            text = f"Your best range is {r['low']} to {r['high']} DPI and you are already inside it. The curve's top is {r['best']}, too close to call."
        else:
            self.res_head.setText(f"{r['best']} DPI suits you best")
            text = f"Your best range is {r['low']} to {r['high']} DPI. Expect about {math.expm1(r['gain']) * 100:.0f} % better scores than at {r['current']} DPI."
        near = min(r["points"], key=lambda q: abs(math.log2(q[0] / r["best"])))
        slow, fast = min(r["points"]), max(r["points"])
        text += f" You overshot {slow[2] * 100:.0f} % of flicks at {slow[0]} DPI, {near[2] * 100:.0f} % at {near[0]} and {fast[2] * 100:.0f} % at {fast[0]}."
        if fps:
            cm = 360 / (trials.YAW[r["game"]] * r["sens"] * r["best"]) * 2.54
            text += (f"\nThat is {cm:.1f} cm for a full turn in {r['game']} at sensitivity {r['sens']:g}. "
                     f"To leave the DPI at {r['current']}, set the game to {r['sens'] * r['best'] / r['current']:.3f} instead.")
        reach = r.get("reach")  # results from 1.0 lack it
        if reach:
            text += f"\nOne comfortable swipe then {'turns you ' + format(reach, '.0f') + ' degrees' if fps else 'moves the pointer ' + format(reach, '.0f') + ' pixels'}."
        if r.get("edge"):
            text = (f"That is the {'fast' if r['edge'] > 0 else 'slow'} end of what was tested, so your best may lie even further. "
                    f"Apply it and run the test again to find out.{text[text.index(' You overshot'):]}")
        self.res_text.setText(text)
        self.curve.show_result(r)
        staged = self.dev.has("dpi_stages")
        self.apply_label.setVisible(staged)
        self.apply_to.setVisible(staged)
        self.apply_to.clear()
        for c, dpi in zip(self.profile["colors"], self.profile["stages"]):
            self.apply_to.addItem(swatch(config.COLORS[c]), f"{c.capitalize()} (now {dpi})")
        self.apply_to.setCurrentIndex(min(r["slot"], self.apply_to.count() - 1))
        self.apply.setText(f"Apply {r['best']} DPI")
        self.applied.setText("")

    def apply_result(self):
        i, dpi = self.apply_to.currentIndex(), self.cfg["result"]["best"]
        if self.state is None or not 0 <= i < len(self.profile["stages"]):
            return
        self.profile["stages"][i] = min(dpi, self.dev.max_dpi)
        self._change(use=i + 1)
        if self.state:
            self._show_result()
            what = self.profile["colors"][i].capitalize() if self.dev.has("dpi_stages") else "The mouse"
            self.applied.setText(f"Applied. {what} is {self.profile['stages'][i]} DPI now.")

    def closeEvent(self, e):
        if self.arena:
            self._leave_test()
        if self.raw:
            self.raw.stop()
        super().closeEvent(e)


def main():
    # PyQt aborts on any error in a click handler unless a hook is set. Report it and carry on.
    sys.excepthook = traceback.print_exception
    app = QApplication(sys.argv[:1])
    app.setApplicationName("RazPal")
    app.setDesktopFileName("razpal")
    app.setWindowIcon(QIcon.fromTheme("razpal"))
    app.setStyle("Fusion")
    window = Window()
    window.show()
    return app.exec()
