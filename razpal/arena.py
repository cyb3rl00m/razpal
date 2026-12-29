"""Full-screen test screen. Draws the trials and feeds them raw mouse counts."""
import math
import statistics

from PyQt6.QtCore import QElapsedTimer, QEvent, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtOpenGLWidgets import QOpenGLWidget

from . import mouse, trials, tune

FLOOR, GRID, INK, MUTED = QColor("#20242c"), QColor("#363d4a"), QColor("#eef0f4"), QColor("#a3acbb")
TARGET, HIT = QColor("#ff9a3d"), QColor("#3ddc6b")
FOV = math.radians(106.26)  # CS2 at 16:9
TITLES = {"flick": "Flick: click the targets", "precision": "Precision: click the small targets",
          "tracking": "Tracking: stay on the moving target"}


class Arena(QOpenGLWidget):
    done = pyqtSignal(object)  # result dict
    stopped = pyqtSignal(str)  # why; empty when the user pressed Esc

    def __init__(self, dev, raw, make_world):
        super().__init__()
        self.dev, self.raw, self.make_world = dev, raw, make_world
        self.setWindowTitle("RazPal test")
        self.setCursor(Qt.CursorShape.BlankCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.current = dev.dpi[0]
        self.session = self.world = self.trial = None
        self.pending, self.scores, self.over = [], {}, 0.0
        self.swipes, self.swiping, self.swipe = [], False, 0
        self.phase = "swipe"  # swipe, ready, play
        self.note = ""
        self.over_with = False
        self.clock = QElapsedTimer()
        self.frameSwapped.connect(self.update)

    def showEvent(self, e):
        self.clock.start()
        self.raw.take()
        super().showEvent(e)

    def closeEvent(self, e):
        self._stop("")
        super().closeEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self._stop("")

    def changeEvent(self, e):
        # Alt+Tab: hand the mouse back at once and start this round again afterwards.
        if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow() and not self.over_with and self.raw.is_alive():
            self.raw.grab(False)
            if self.phase == "play":
                self._ready("Paused. That round starts again.")
        super().changeEvent(e)

    def _stop(self, why):
        if not self.over_with:
            self.over_with = True
            self.stopped.emit(why)

    # --- flow -------------------------------------------------------------------------

    def _ready(self, note=""):
        dpi = self.session.next_dpi()
        if dpi is None:
            self.over_with = True
            result = self.session.result()
            reach = statistics.median(self.swipes) / 2.54 * result["best"] * self.world.gain
            self.done.emit(result | {"reach": reach})
            return
        mouse.set_dpi(self.dev, dpi)  # the real mouse runs at the tested DPI, nothing is faked
        self.real = self.dev.dpi[0]
        self.pending, self.scores, self.over = trials.battery(self.world), {}, 0.0
        self.trial, self.phase, self.note = None, "ready", note

    def _advance(self):
        t = self.trial
        self.scores[t.name] = t.score
        if t.name == "flick":
            self.over = t.overshoot
        self.trial = None
        if self.pending:
            return
        if self.dev.dpi[0] != self.real:
            self._ready("The DPI changed during that round, so it starts again. Do not press the DPI button.")
            return
        self.session.add(self.real, self.scores, self.over)
        self._ready()

    def tick(self):
        if self.over_with:
            return
        dt = min(self.clock.restart() / 1000, 0.1)
        if self.raw.error:
            return self._stop("The mouse was disconnected during the test.")
        try:
            self.raw.grab(self.isActiveWindow())
            dx, dy, presses = self.raw.take()
            if self.phase == "swipe":
                self._swipe(dx, presses)
            elif self.phase == "ready":
                if any(presses):
                    self.phase = "play"
            elif self.trial is None:
                self.trial, self.lead = self.pending.pop(0), 1.2
            elif self.lead > 0:
                self.lead -= dt  # short pause to read which test comes next
            else:
                self.trial.step(dt, dx, dy, presses)
                if self.trial.finished:
                    self._advance()
        except Exception as e:  # driver or D-Bus failure: leave cleanly so the DPI gets restored
            self._stop(f"The mouse stopped answering: {e}")

    def _swipe(self, dx, presses):
        for down in presses:
            if down:
                self.swiping, self.swipe = True, 0
            elif self.swiping:
                self.swiping = False
                cm = abs(self.swipe) / self.current * 2.54
                if cm < 3:
                    self.note = "Too short. Hold the left button for the whole swipe."
                else:
                    self.swipes.append(cm)
                    self.note = f"{cm:.0f} cm"
        if self.swiping:
            self.swipe += dx
        if len(self.swipes) == 3:
            self.world = self.make_world(self.width(), self.height())
            floor = self.world.min_dpi(statistics.median(self.swipes))
            self.session = tune.Session(self.current, floor, self.dev.max_dpi)
            self._ready()

    # --- drawing ----------------------------------------------------------------------

    def paintGL(self):
        self.tick()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), FLOOR)
        if self.phase == "swipe":
            self._text(p, "How far can you swipe?",
                       "Put the mouse at the left edge of your mousepad.\nHold the left button, swipe right as far as is comfortable, let go.",
                       f"Swipe {min(len(self.swipes) + 1, 3)} of 3    {self.note}")
        elif self.phase == "ready":
            s = self.session
            total = len(s.rounds) + len(s.queue) + (0 if s.refined else len(tune.REFINE))
            self._text(p, f"Round {len(s.rounds) + 1} of {total}",
                       "The speed has changed. RazPal does not show the DPI, so it cannot influence you.\n"
                       "Put the mouse in the middle of your mousepad and click to start.", self.note)
        elif self.trial and self.lead > 0:
            self._text(p, TITLES[self.trial.name], "", "")
        elif self.trial:
            self._scene(p)
        p.end()

    def _text(self, p, head, body, foot):
        w, h = self.width(), self.height()
        for text, size, color, y in ((head, 30, INK, 0.34), (body, 14, MUTED, 0.45), (foot, 14, TARGET, 0.6), ("Esc stops the test and restores your settings", 11, MUTED, 0.9)):
            f = QFont(self.font())
            f.setPointSize(size)
            f.setWeight(QFont.Weight.DemiBold if size == 30 else QFont.Weight.Normal)
            p.setFont(f)
            p.setPen(color)
            p.drawText(QRectF(0, h * y, w, h * 0.12), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)

    def _project(self, yaw, pitch):
        """Direction in degrees to a point on screen, seen from where the player looks."""
        focal = self.width() / 2 / math.tan(FOV / 2)
        vy = math.radians(self.trial.pos[1])
        a, b = math.radians(yaw - self.trial.pos[0]), math.radians(pitch)
        x, y, z = math.cos(b) * math.sin(a), math.sin(b), math.cos(b) * math.cos(a)
        y, z = y * math.cos(vy) - z * math.sin(vy), y * math.sin(vy) + z * math.cos(vy)
        if z < 0.15:
            return None
        return QPointF(self.width() / 2 + x / z * focal, self.height() / 2 + y / z * focal)

    def _scene(self, p):
        t, fps = self.trial, self.world.fps
        center = QPointF(self.width() / 2, self.height() / 2)
        if fps:
            p.setPen(QPen(GRID, 1.5))
            base = round(t.pos[0] / 10) * 10
            for yaw in range(base - 70, base + 71, 10):
                self._line(p, [(yaw, v) for v in range(-40, 41, 10)])
            for pitch in range(-40, 41, 10):
                self._line(p, [(yaw, pitch) for yaw in range(base - 70, base + 71, 10)])
            spot, aim = self._project(*t.target), center
            r = math.radians(t.radius) * self.width() / 2 / math.tan(FOV / 2)
        else:
            spot, aim, r = QPointF(*t.target), QPointF(*t.pos), t.radius
        on = math.dist(t.pos, t.target) <= t.radius
        if spot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(HIT if on and t.name == "tracking" else TARGET)
            p.drawEllipse(spot, r, r)
        for width, color in ((5, QColor("#101216")), (2, INK)):  # open centre, so small targets stay visible
            p.setPen(QPen(color, width))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                p.drawLine(aim + QPointF(dx * 7, dy * 7), aim + QPointF(dx * 14, dy * 14))
            p.drawPoint(aim)

    def _line(self, p, points):
        prev = None
        for yaw, pitch in points:
            q = self._project(yaw, pitch)
            if q and prev:
                p.drawLine(prev, q)
            prev = q
