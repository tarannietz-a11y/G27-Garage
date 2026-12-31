from __future__ import annotations

import math
import sys
from typing import Any

from evdev import InputDevice

from PySide6.QtCore import Qt, QTimer, QSocketNotifier
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .cli import (
    GEAR_CODES,
    PEDALS,
    STEERING_CODE,
    apply_input_event,
    build_state,
    open_g27,
)
from .config import (
    AppConfig,
    ConfigError,
    config_path,
    load_config,
    save_config,
)
from .force_feedback import (
    AUTOCENTER_WARNING_PERCENT,
    CENTER_TOLERANCE_PERCENT,
    disable_autocenter,
    enable_autocenter,
    set_autocenter_strength,
)


APP_STYLE = """
QMainWindow, QWidget#root {
    background: #10151d;
    color: #e8edf5;
    font-family: "Inter", "Noto Sans", sans-serif;
    font-size: 13px;
}
QFrame#sidebar {
    background: #151d28;
    border: 1px solid #263344;
    border-radius: 14px;
}
QFrame#card {
    background: #171f2b;
    border: 1px solid #2a384a;
    border-radius: 14px;
}
QLabel#muted { color: #91a0b4; }
QLabel#pageTitle {
    color: #f3f6fb;
    font-size: 25px;
    font-weight: 750;
}
QLabel#cardTitle {
    color: #a9bad0;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#bigValue {
    color: #f4f7fb;
    font-size: 35px;
    font-weight: 800;
}
QPushButton#navButton {
    color: #aebbd0;
    background: transparent;
    border: 0;
    border-radius: 9px;
    padding: 11px 13px;
    text-align: left;
    font-weight: 650;
}
QPushButton#navButton:hover { background: #202c3b; color: white; }
QPushButton#navButton:checked {
    background: #203d43;
    color: #70e0c0;
}
QPushButton#primaryButton {
    background: #1b9476;
    color: white;
    border: 0;
    border-radius: 9px;
    padding: 10px 16px;
    font-weight: 750;
}
QPushButton#primaryButton:hover { background: #23ad8a; }
QPushButton#secondaryButton {
    background: #263547;
    color: #eaf0f8;
    border: 1px solid #3b4d63;
    border-radius: 9px;
    padding: 9px 14px;
    font-weight: 650;
}
QPushButton#secondaryButton:hover { background: #30445b; }
QSlider::groove:horizontal {
    height: 8px;
    background: #2b394b;
    border-radius: 4px;
}
QSlider::sub-page:horizontal {
    background: #36c7a2;
    border-radius: 4px;
}
QSlider::handle:horizontal {
    background: #eafff8;
    width: 18px;
    margin: -6px 0;
    border-radius: 9px;
    border: 2px solid #36c7a2;
}
QProgressBar {
    background: #283647;
    border: 0;
    border-radius: 6px;
    height: 15px;
    text-align: center;
}
QProgressBar::chunk {
    background: #36c7a2;
    border-radius: 6px;
}
QCheckBox { spacing: 9px; color: #e8edf5; font-weight: 600; }
QCheckBox::indicator {
    width: 18px; height: 18px;
    border-radius: 5px;
    border: 1px solid #53667c;
    background: #202b39;
}
QCheckBox::indicator:checked {
    background: #1b9476;
    border-color: #36c7a2;
}
"""


def card(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 18)
    layout.setSpacing(12)
    heading = QLabel(title.upper())
    heading.setObjectName("cardTitle")
    layout.addWidget(heading)
    return frame, layout


def muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    return label


class SteeringGauge(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.percent = 0.0
        self.raw = 0
        self.autocenter_active = False
        self.setMinimumSize(250, 205)

    def set_value(
        self,
        percent: float,
        raw: int,
        autocenter_active: bool = False,
    ) -> None:
        self.percent = max(-100.0, min(100.0, percent))
        self.raw = raw
        self.autocenter_active = autocenter_active
        self.update()

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        height = self.height()
        cx = width / 2
        cy = height * 0.59
        radius = min(width * 0.36, height * 0.40)

        arc = QPen(QColor("#2b3a4d"), 13)
        arc.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(arc)
        painter.drawArc(
            int(cx - radius),
            int(cy - radius),
            int(radius * 2),
            int(radius * 2),
            225 * 16,
            -270 * 16,
        )

        active = QPen(QColor("#36c7a2"), 13)
        active.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(active)
        span = -int((self.percent + 100.0) / 200.0 * 270.0 * 16)
        painter.drawArc(
            int(cx - radius),
            int(cy - radius),
            int(radius * 2),
            int(radius * 2),
            225 * 16,
            span,
        )

        painter.setPen(QPen(QColor("#91a0b4"), 2))
        painter.setFont(QFont("Inter", 9, QFont.Weight.DemiBold))
        for value in (-100, -50, 0, 50, 100):
            angle = (225.0 - (value + 100.0) / 200.0 * 270.0) * 3.1415926535 / 180.0
            inner = radius - 17
            outer = radius - 5
            x1 = cx + inner * math.cos(angle)
            y1 = cy - inner * math.sin(angle)
            x2 = cx + outer * math.cos(angle)
            y2 = cy - outer * math.sin(angle)
            painter.drawLine(int(x1), int(y1), int(x2), int(y2))

        angle = (225.0 - (self.percent + 100.0) / 200.0 * 270.0) * 3.1415926535 / 180.0
        needle_radius = radius - 25
        nx = cx + needle_radius * math.cos(angle)
        ny = cy - needle_radius * math.sin(angle)
        painter.setPen(QPen(QColor("#f6fbff"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(int(cx), int(cy), int(nx), int(ny))
        painter.setBrush(QBrush(QColor("#36c7a2")))
        painter.setPen(QPen(Qt.PenStyle.NoPen))
        painter.drawEllipse(int(cx - 8), int(cy - 8), 16, 16)

        painter.setPen(QColor("#f3f6fb"))
        painter.setFont(QFont("Inter", 22, QFont.Weight.Bold))
        painter.drawText(
            0, int(cy + 10), width, 34,
            Qt.AlignmentFlag.AlignHCenter,
            f"{self.percent:+.1f}%",
        )
        painter.setPen(QColor("#91a0b4"))
        painter.setFont(QFont("Inter", 9))
        painter.drawText(
            0, int(cy + 37), width, 20,
            Qt.AlignmentFlag.AlignHCenter,
            f"RAW {self.raw}",
        )
        if not self.autocenter_active:
            status = "AUTO-CENTER OFF"
            status_color = QColor("#91a0b4")
        elif abs(self.percent) <= CENTER_TOLERANCE_PERCENT:
            status = "CENTERED · WITHIN ±1%"
            status_color = QColor("#72e0bf")
        else:
            status = "RETURNING TO CENTER"
            status_color = QColor("#f0c46a")
        painter.setPen(status_color)
        painter.setFont(QFont("Inter", 9, QFont.Weight.DemiBold))
        painter.drawText(
            0, int(cy + 57), width, 20,
            Qt.AlignmentFlag.AlignHCenter,
            status,
        )


class VirtualSteeringWheel(QWidget):
    """Circular virtual G27 steering wheel with a 900-degree lock-to-lock range."""

    TOTAL_RANGE_DEGREES = 900.0
    HALF_RANGE_DEGREES = TOTAL_RANGE_DEGREES / 2.0

    def __init__(self) -> None:
        super().__init__()
        self.angle_degrees = 0.0
        self.raw = 0
        self.setMinimumSize(150, 205)
        self.setToolTip(
            "Virtual steering wheel: 900 degrees total, "
            "from -450 degrees to +450 degrees."
        )

    def set_position(self, percent: float, raw: int) -> None:
        clamped = max(-100.0, min(100.0, percent))
        self.angle_degrees = (
            clamped / 100.0 * self.HALF_RANGE_DEGREES
        )
        self.raw = raw
        self.update()

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()
        cx = width / 2.0
        cy = height * 0.43
        radius = max(35.0, min(width * 0.34, height * 0.34))

        # The tyre stays circular while its spokes and top marker rotate.
        painter.setPen(QPen(QColor("#0b1017"), 24))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(
            int(cx - radius),
            int(cy - radius),
            int(radius * 2),
            int(radius * 2),
        )
        painter.setPen(QPen(QColor("#53677d"), 17))
        painter.drawEllipse(
            int(cx - radius),
            int(cy - radius),
            int(radius * 2),
            int(radius * 2),
        )
        painter.setPen(QPen(QColor("#253345"), 3))
        painter.drawEllipse(
            int(cx - radius + 10),
            int(cy - radius + 10),
            int((radius - 10) * 2),
            int((radius - 10) * 2),
        )

        painter.save()
        painter.translate(cx, cy)
        painter.rotate(self.angle_degrees)

        # Three-spoke steering wheel structure.
        spoke_pen = QPen(QColor("#91a4ba"), 15)
        spoke_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(spoke_pen)
        painter.drawLine(0, -8, 0, int(-radius + 14))
        painter.drawLine(0, 7, int(-radius * 0.66), int(radius * 0.43))
        painter.drawLine(0, 7, int(radius * 0.66), int(radius * 0.43))

        # Coloured top marker makes the wheel's orientation easy to read.
        marker_pen = QPen(QColor("#36c7a2"), 7)
        marker_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(marker_pen)
        painter.drawLine(0, int(-radius - 1), 0, int(-radius + 16))

        painter.setPen(QPen(QColor("#17212d"), 2))
        painter.setBrush(QBrush(QColor("#26384b")))
        hub_radius = max(16, int(radius * 0.30))
        painter.drawEllipse(
            -hub_radius,
            -hub_radius,
            hub_radius * 2,
            hub_radius * 2,
        )
        painter.setPen(QPen(QColor("#36c7a2"), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(
            -hub_radius + 4,
            -hub_radius + 4,
            (hub_radius - 4) * 2,
            (hub_radius - 4) * 2,
        )

        painter.setPen(QColor("#eaf3fb"))
        painter.setFont(QFont("Inter", max(8, int(radius * 0.19)), QFont.Weight.Bold))
        painter.drawText(
            -hub_radius,
            -hub_radius,
            hub_radius * 2,
            hub_radius * 2,
            Qt.AlignmentFlag.AlignCenter,
            "G27",
        )
        painter.restore()

        painter.setPen(QColor("#f3f6fb"))
        painter.setFont(QFont("Inter", 15, QFont.Weight.Bold))
        painter.drawText(
            0,
            int(cy + radius + 17),
            width,
            23,
            Qt.AlignmentFlag.AlignHCenter,
            f"{self.angle_degrees:+.1f}°",
        )
        painter.setPen(QColor("#91a0b4"))
        painter.setFont(QFont("Inter", 8, QFont.Weight.DemiBold))
        painter.drawText(
            0,
            int(cy + radius + 37),
            width,
            18,
            Qt.AlignmentFlag.AlignHCenter,
            "900° LOCK-TO-LOCK",
        )


class PedalAssembly(QWidget):
    """Live, painted front view of the three G27 pedals."""

    NAMES = ("CLUTCH", "BRAKE", "THROTTLE")
    LABELS = {
        "THROTTLE": "GAS",
        "BRAKE": "BRAKE",
        "CLUTCH": "CLUTCH",
    }
    WIDTH_FACTORS = {
        "THROTTLE": 0.72,
        "BRAKE": 1.0,
        "CLUTCH": 1.0,
    }

    def __init__(self) -> None:
        super().__init__()
        self.percent = {name: 0.0 for name in self.NAMES}
        self.setMinimumSize(300, 185)
        self.setToolTip(
            "Live G27 pedals. Each pedal moves with its physical input axis."
        )

    def set_percent(self, name: str, percent: float) -> None:
        if name not in self.percent:
            return
        self.percent[name] = max(0.0, min(100.0, percent))
        self.update()

    def paintEvent(self, event: Any) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        width = self.width()
        height = self.height()
        cell_width = width / 3.0
        platform_top = int(height * 0.77)

        # Shared footplate and upper mounting rail.
        painter.setPen(QPen(QColor("#263548"), 1))
        painter.setBrush(QColor("#111923"))
        painter.drawRoundedRect(
            9, platform_top, width - 18, max(12, int(height * 0.09)), 9, 9
        )
        painter.setPen(QPen(QColor("#40536a"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(20, platform_top + 5, width - 20, platform_top + 5)

        rail_y = int(height * 0.12)
        painter.setPen(QPen(QColor("#34465b"), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(int(cell_width * 0.35), rail_y, int(width - cell_width * 0.35), rail_y)

        for index, name in enumerate(self.NAMES):
            center_x = cell_width * (index + 0.5)
            pivot_y = int(height * 0.19)
            pressed = self.percent[name] / 100.0
            pad_width = int(min(54.0, cell_width * 0.48) * self.WIDTH_FACTORS[name])
            pad_height = int(height * 0.31)
            # Front view: pressing the pedal foreshortens its face, while
            # a small downward shift gives the impression of the plate swinging
            # down instead of growing longer or leaning sideways.
            tilt_degrees = pressed * 32.0
            depth_projection = math.cos(math.radians(tilt_degrees))
            downward_travel = pressed * height * 0.11
            pad_top = int(height * 0.24 + downward_travel)

            painter.save()
            painter.translate(center_x, pivot_y)
            painter.scale(1.0, depth_projection)

            # Steel linkage from the pivot to the aluminium pedal face.
            linkage_pen = QPen(QColor("#71849a"), 7)
            linkage_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(linkage_pen)
            painter.drawLine(0, 5, 0, pad_top + 8)
            painter.setPen(QPen(QColor("#aab8c8"), 2))
            painter.drawLine(-2, 9, -2, pad_top + 5)

            # Shadow underneath the brushed-metal pedal plate.
            painter.setPen(QPen(Qt.PenStyle.NoPen))
            painter.setBrush(QColor("#080d13"))
            painter.drawRoundedRect(
                -pad_width // 2 + 3, pad_top + 4, pad_width, pad_height, 8, 8
            )

            metal = QLinearGradient(0.0, float(pad_top), 0.0, float(pad_top + pad_height))
            metal.setColorAt(0.0, QColor("#c6d0dc"))
            metal.setColorAt(0.45, QColor("#8798aa"))
            metal.setColorAt(1.0, QColor("#536579"))
            painter.setBrush(metal)
            painter.setPen(QPen(QColor("#dce5ef"), 1.4))
            painter.drawRoundedRect(
                -pad_width // 2, pad_top, pad_width, pad_height, 8, 8
            )

            # Three dark grip ribs across each pedal face.
            rib_pen = QPen(QColor("#263443"), 3)
            rib_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(rib_pen)
            for rib_y in (
                pad_top + int(pad_height * 0.28),
                pad_top + int(pad_height * 0.50),
                pad_top + int(pad_height * 0.72),
            ):
                painter.drawLine(
                    -pad_width // 2 + 7, rib_y, pad_width // 2 - 7, rib_y
                )

            # Pivot cap.
            painter.setPen(QPen(QColor("#111923"), 2))
            painter.setBrush(QColor("#8da0b4"))
            painter.drawEllipse(-7, -7, 14, 14)
            painter.setBrush(QColor("#36c7a2"))
            painter.setPen(QPen(Qt.PenStyle.NoPen))
            painter.drawEllipse(-3, -3, 6, 6)
            painter.restore()

            label_color = QColor("#72e0bf") if pressed > 0.01 else QColor("#a9bad0")
            painter.setPen(label_color)
            painter.setFont(QFont("Inter", 8, QFont.Weight.Bold))
            painter.drawText(
                int(center_x - cell_width / 2),
                int(height * 0.82),
                int(cell_width),
                14,
                Qt.AlignmentFlag.AlignHCenter,
                self.LABELS[name],
            )
            painter.setPen(QColor("#f3f6fb"))
            painter.setFont(QFont("Inter", 10, QFont.Weight.Bold))
            painter.drawText(
                int(center_x - cell_width / 2),
                int(height * 0.92),
                int(cell_width),
                14,
                Qt.AlignmentFlag.AlignHCenter,
                f"{round(self.percent[name]):d}%",
            )


class PowerHandoffSimulator(QWidget):
    """Fictional two-input arcade power core with a smoothed visual output."""

    def __init__(self) -> None:
        super().__init__()
        self.throttle = 0.0
        self.clutch = 0.0
        self.gear = 0
        self.output = 0.0
        self.score = 0
        self._score_elapsed_ms = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        intro = QLabel(
            "FICTIONAL POWER CORE · GAS AND CLUTCH ARE TWO ARCADE INPUT CHANNELS"
        )
        intro.setObjectName("cardTitle")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        inputs_card, inputs_layout = card("Dual input")
        self.throttle_label = QLabel("GAS INPUT  ·  0%")
        self.clutch_label = QLabel("CLUTCH INPUT  ·  0%")
        self.throttle_bar = QProgressBar()
        self.clutch_bar = QProgressBar()
        for bar in (self.throttle_bar, self.clutch_bar):
            bar.setRange(0, 100)
            bar.setTextVisible(False)
        inputs_layout.addWidget(self.throttle_label)
        inputs_layout.addWidget(self.throttle_bar)
        inputs_layout.addWidget(self.clutch_label)
        inputs_layout.addWidget(self.clutch_bar)
        layout.addWidget(inputs_card)

        output_card, output_layout = card("Smooth energy handoff")
        self.output_value = QLabel("0%")
        self.output_value.setObjectName("bigValue")
        self.output_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.output_bar = QProgressBar()
        self.output_bar.setRange(0, 100)
        self.output_bar.setTextVisible(False)
        self.quality_label = QLabel("FLOW QUALITY  ·  100%")
        self.quality_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.quality_bar = QProgressBar()
        self.quality_bar.setRange(0, 100)
        self.quality_bar.setTextVisible(False)
        output_layout.addWidget(self.output_value)
        output_layout.addWidget(self.output_bar)
        output_layout.addWidget(self.quality_label)
        output_layout.addWidget(self.quality_bar)
        layout.addWidget(output_card)

        status_row = QHBoxLayout()
        self.gear_label = QLabel("CHANNEL  ·  NEUTRAL")
        self.gear_label.setObjectName("bigValue")
        self.score_label = QLabel("SCORE  ·  0000")
        self.score_label.setObjectName("bigValue")
        status_row.addWidget(self.gear_label, 1)
        status_row.addWidget(self.score_label, 1)
        layout.addLayout(status_row)

        explanation = QLabel(
            "Arcade rule: both input channels feed the fictional core. "
            "Its output eases toward the combined input instead of jumping. "
            "This is not a real vehicle or drivetrain model."
        )
        explanation.setWordWrap(True)
        explanation.setObjectName("muted")
        layout.addWidget(explanation)
        layout.addStretch(1)

        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self._advance_simulation)
        self.timer.start()

    def set_inputs(self, throttle: float, clutch: float, gear: int) -> None:
        self.throttle = max(0.0, min(100.0, throttle))
        self.clutch = max(0.0, min(100.0, clutch))
        self.gear = gear
        self.throttle_bar.setValue(round(self.throttle))
        self.clutch_bar.setValue(round(self.clutch))
        self.throttle_label.setText(f"GAS INPUT  ·  {round(self.throttle)}%")
        self.clutch_label.setText(f"CLUTCH INPUT  ·  {round(self.clutch)}%")
        if gear == 0:
            self.gear_label.setText("CHANNEL  ·  NEUTRAL")
        elif gear == -1:
            self.gear_label.setText("CHANNEL  ·  R")
        else:
            self.gear_label.setText(f"CHANNEL  ·  {gear}")

    def _advance_simulation(self) -> None:
        gas_signal = self.throttle / 100.0
        clutch_signal = self.clutch / 100.0

        # Deliberately fictional rule: both channels add energy to the arcade core.
        # This does not model clutch engagement or real-world vehicle behaviour.
        target = 100.0 * math.sqrt(gas_signal * clutch_signal)
        if self.gear == 0:
            target = 0.0

        previous = self.output
        self.output += (target - self.output) * 0.12
        change = abs(self.output - previous)
        quality = max(0, min(100, round(100.0 - change * 8.0)))

        self.output_value.setText(f"{round(self.output)}%")
        self.output_bar.setValue(round(self.output))
        self.quality_bar.setValue(quality)
        self.quality_label.setText(f"FLOW QUALITY  ·  {quality}%")

        # Award arcade points for maintaining a stable, active output in a channel.
        if self.gear != 0 and self.output >= 20.0 and quality >= 80:
            self._score_elapsed_ms += self.timer.interval()
            while self._score_elapsed_ms >= 1000:
                self.score += 10
                self._score_elapsed_ms -= 1000
                self.score_label.setText(f"SCORE  ·  {self.score:04d}")
        else:
            self._score_elapsed_ms = 0


class GarageWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.config = load_config()
        self.device: InputDevice | None = None
        self.state: dict[str, Any] | None = None
        self.notifier: QSocketNotifier | None = None
        self.autocenter_active = False
        self._syncing_sliders = False

        self.setWindowTitle(f"G27 Garage {__version__}")
        self.resize(1120, 760)
        self.setMinimumSize(900, 650)
        self.setStyleSheet(APP_STYLE)

        root = QWidget()
        root.setObjectName("root")
        outer = QHBoxLayout(root)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(16)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(190)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(13, 18, 13, 16)
        side.setSpacing(8)

        brand = QLabel("G27\nGARAGE")
        brand.setStyleSheet("font-size: 23px; font-weight: 900; color: #f3f6fb; padding: 5px 8px;")
        side.addWidget(brand)
        side.addSpacing(18)

        self.stack = QStackedWidget()
        self.nav_buttons: list[QPushButton] = []
        for label, page_index in (
            ("▦   Dashboard", 0),
            ("⚙   Settings", 1),
            ("◈   Simulator", 2),
            ("ⓘ   About", 3),
        ):
            button = QPushButton(label)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.clicked.connect(
                lambda checked=False, index=page_index: self.show_page(index)
            )
            side.addWidget(button)
            self.nav_buttons.append(button)

        side.addStretch(1)
        side.addWidget(muted(f"Version {__version__}"))

        self.dashboard_page = self._build_dashboard()
        self.settings_page = self._build_settings()
        self.simulator_page = self._build_simulator()
        self.about_page = self._build_about()
        self.stack.addWidget(self.dashboard_page)
        self.stack.addWidget(self.settings_page)
        self.stack.addWidget(self.simulator_page)
        self.stack.addWidget(self.about_page)

        outer.addWidget(sidebar)
        outer.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.show_page(0)

        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self._try_reconnect)
        self.status_timer.start(2500)
        self._connect_device()

        QTimer.singleShot(0, self._maybe_enable_saved_autocenter)

    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)

    def _build_dashboard(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(15)

        top = QHBoxLayout()
        heading = QVBoxLayout()
        title = QLabel("Dashboard")
        title.setObjectName("pageTitle")
        heading.addWidget(title)
        heading.addWidget(muted("Live view of your Logitech G27 hardware."))
        top.addLayout(heading)
        top.addStretch(1)
        self.connection_label = QLabel("SEARCHING FOR G27…")
        self.connection_label.setStyleSheet(
            "background: #253747; color: #e8edf5; padding: 8px 12px; border-radius: 9px; font-weight: 750;"
        )
        top.addWidget(self.connection_label, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)

        first_row = QHBoxLayout()
        first_row.setSpacing(14)

        steering_card, steering_layout = card("Steering · 900°")
        steering_visuals = QHBoxLayout()
        steering_visuals.setSpacing(5)
        self.steering_gauge = SteeringGauge()
        self.steering_gauge.setMinimumSize(150, 205)
        self.virtual_steering_wheel = VirtualSteeringWheel()
        steering_visuals.addWidget(self.steering_gauge, 1)
        steering_visuals.addWidget(self.virtual_steering_wheel, 1)
        steering_layout.addLayout(steering_visuals)
        first_row.addWidget(steering_card, 3)

        pedals_card, pedals_layout = card("Pedals")
        self.pedal_assembly = PedalAssembly()
        pedals_layout.addWidget(self.pedal_assembly, 1)
        pedals_layout.addStretch(1)
        first_row.addWidget(pedals_card, 2)

        layout.addLayout(first_row, 3)

        second_row = QHBoxLayout()
        second_row.setSpacing(14)

        shifter_card, shifter_layout = card("H-pattern shifter")
        self.gear_value = QLabel("N")
        self.gear_value.setObjectName("bigValue")
        self.gear_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gear_detail = muted("NEUTRAL")
        self.gear_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        shifter_layout.addWidget(self.gear_value)
        shifter_layout.addWidget(self.gear_detail)
        gear_grid = QGridLayout()
        gear_grid.setSpacing(6)
        self.gear_labels: dict[int, QLabel] = {}
        for gear, text, row, col in (
            (1, "1", 0, 0), (3, "3", 0, 1), (5, "5", 0, 2),
            (2, "2", 1, 0), (4, "4", 1, 1), (6, "6", 1, 2),
            (-1, "R", 2, 0),
        ):
            label = QLabel(text)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setMinimumHeight(34)
            label.setStyleSheet(
                "background: #253244; border-radius: 7px; color: #aebbd0; font-weight: 800;"
            )
            gear_grid.addWidget(label, row, col)
            self.gear_labels[gear] = label
        shifter_layout.addLayout(gear_grid)
        second_row.addWidget(shifter_card, 1)

        ffb_card, ffb_layout = card("Force feedback · auto-center")
        ffb_head = QHBoxLayout()
        self.ffb_value = QLabel(f"{self.config.autocenter_strength_percent}%")
        self.ffb_value.setObjectName("bigValue")
        self.ffb_toggle = QPushButton("ENABLE AUTO-CENTER")
        self.ffb_toggle.setObjectName("primaryButton")
        self.ffb_toggle.clicked.connect(self._toggle_autocenter)
        ffb_head.addWidget(self.ffb_value)
        ffb_head.addStretch(1)
        ffb_head.addWidget(self.ffb_toggle)
        ffb_layout.addLayout(ffb_head)

        self.ffb_slider = QSlider(Qt.Orientation.Horizontal)
        self.ffb_slider.setRange(1, 100)
        self.ffb_slider.setSingleStep(1)
        self.ffb_slider.setPageStep(5)
        self.ffb_slider.setValue(self.config.autocenter_strength_percent)
        self.ffb_slider.valueChanged.connect(self._on_strength_changed)
        ffb_layout.addWidget(self.ffb_slider)
        ffb_ends = QHBoxLayout()
        ffb_ends.addWidget(muted("1%"))
        ffb_ends.addStretch(1)
        ffb_ends.addWidget(muted("100%"))
        ffb_layout.addLayout(ffb_ends)
        self.ffb_warning = QLabel("")
        self.ffb_warning.setWordWrap(True)
        self.ffb_warning.setStyleSheet("color: #f0c46a; font-weight: 700;")
        ffb_layout.addWidget(self.ffb_warning)
        ffb_layout.addStretch(1)
        second_row.addWidget(ffb_card, 2)
        layout.addLayout(second_row, 2)

        self.dashboard_hint = muted(
            "Move the wheel, press the pedals, or select a gear to see live values."
        )
        layout.addWidget(self.dashboard_hint)
        return page

    def _build_settings(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(16)

        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        layout.addWidget(muted("Preferences are saved automatically on this Raspberry Pi."))

        startup_card, startup_layout = card("Startup behavior")
        self.startup_checkbox = QCheckBox(
            "Enable auto-center automatically when G27 Garage starts"
        )
        self.startup_checkbox.setChecked(self.config.autocenter_enabled)
        self.startup_checkbox.toggled.connect(self._on_startup_preference_changed)
        startup_layout.addWidget(self.startup_checkbox)
        startup_layout.addWidget(
            muted("A safety confirmation is still shown before force feedback is activated.")
        )
        layout.addWidget(startup_card)

        strength_card, strength_layout = card("Default force-feedback strength")
        self.settings_strength_value = QLabel(
            f"{self.config.autocenter_strength_percent}%"
        )
        self.settings_strength_value.setObjectName("bigValue")
        strength_layout.addWidget(self.settings_strength_value)
        self.settings_slider = QSlider(Qt.Orientation.Horizontal)
        self.settings_slider.setRange(1, 100)
        self.settings_slider.setSingleStep(1)
        self.settings_slider.setPageStep(5)
        self.settings_slider.setValue(self.config.autocenter_strength_percent)
        self.settings_slider.valueChanged.connect(self._on_strength_changed)
        strength_layout.addWidget(self.settings_slider)
        self.settings_warning = QLabel("")
        self.settings_warning.setWordWrap(True)
        self.settings_warning.setStyleSheet("color: #f0c46a; font-weight: 700;")
        strength_layout.addWidget(self.settings_warning)
        layout.addWidget(strength_card)

        path_card, path_layout = card("Configuration file")
        path_value = QLabel(str(config_path()))
        path_value.setWordWrap(True)
        path_layout.addWidget(path_value)
        layout.addWidget(path_card)
        layout.addStretch(1)
        return page

    def _build_simulator(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 4, 10, 4)
        layout.setSpacing(16)

        title = QLabel("Mechanical Challenge")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        layout.addWidget(
            muted(
                "A fictional arcade system driven by your G27 pedals and H-pattern shifter."
            )
        )

        simulator_card, simulator_layout = card("Power transfer")
        self.power_handoff_simulator = PowerHandoffSimulator()
        simulator_layout.addWidget(self.power_handoff_simulator)
        layout.addWidget(simulator_card, 1)
        return page

    def _build_about(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 4, 10, 4)
        title = QLabel("About G27 Garage")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        layout.addWidget(muted(f"Version {__version__}"))
        description = QLabel(
            "A local Linux control center for the Logitech G27 Racing Wheel.\n\n"
            "Live steering, pedal and H-pattern monitoring, persistent settings, "
            "and the G27 driver's hardware autocenter control."
        )
        description.setWordWrap(True)
        description.setStyleSheet("font-size: 15px; line-height: 1.5;")
        layout.addWidget(description)
        layout.addStretch(1)
        return page

    def _connect_device(self) -> None:
        if self.device is not None:
            return
        try:
            self.device = open_g27()
            self.state = build_state(self.device)
            self.notifier = QSocketNotifier(
                self.device.fd,
                QSocketNotifier.Type.Read,
                self,
            )
            self.notifier.activated.connect(self._read_device_events)
            self.connection_label.setText("●  G27 CONNECTED")
            self.connection_label.setStyleSheet(
                "background: #173b34; color: #72e0bf; padding: 8px 12px; border-radius: 9px; font-weight: 800;"
            )
            self.dashboard_hint.setText(
                f"{self.device.name} · USB {self.device.info.vendor:04x}:{self.device.info.product:04x}"
            )
            self._refresh_hardware()
        except (OSError, RuntimeError) as exc:
            self.device = None
            self.state = None
            self.connection_label.setText("●  G27 NOT CONNECTED")
            self.connection_label.setStyleSheet(
                "background: #4a2b31; color: #ff9a9f; padding: 8px 12px; border-radius: 9px; font-weight: 800;"
            )
            self.dashboard_hint.setText(f"Could not open G27: {exc}")

    def _try_reconnect(self) -> None:
        if self.device is None:
            self._connect_device()

    def _read_device_events(self, *_args: Any) -> None:
        if self.device is None or self.state is None:
            return
        try:
            for event in self.device.read():
                apply_input_event(event, self.state)
            self._refresh_hardware()
        except BlockingIOError:
            return
        except OSError as exc:
            if self.notifier is not None:
                self.notifier.setEnabled(False)
                self.notifier.deleteLater()
                self.notifier = None
            self.dashboard_hint.setText(f"G27 input error: {exc}")
            if self.autocenter_active:
                self._deactivate_autocenter()
            if self.device is not None:
                self.device.close()
            self.device = None
            self.state = None
            self.connection_label.setText("●  G27 DISCONNECTED")
            self.connection_label.setStyleSheet(
                "background: #4a2b31; color: #ff9a9f; padding: 8px 12px; border-radius: 9px; font-weight: 800;"
            )

    def _refresh_hardware(self) -> None:
        if self.state is None:
            return

        abs_info = self.state["abs_info"]
        value = self.state["axes"].get(STEERING_CODE, 0)
        info = abs_info.get(STEERING_CODE)
        if info is not None and info.max > info.min:
            normalized = (value - info.min) / (info.max - info.min)
            percent = (normalized * 2.0 - 1.0) * 100.0
            self.steering_gauge.set_value(percent, value, self.autocenter_active)
            self.virtual_steering_wheel.set_position(percent, value)

        pedal_values = {"THROTTLE": 0.0, "BRAKE": 0.0, "CLUTCH": 0.0}
        for name, code in PEDALS:
            axis = abs_info.get(code)
            if axis is None:
                continue
            raw = self.state["axes"].get(code, axis.value)
            span = axis.max - axis.min
            pressed = (axis.max - raw) / span * 100.0 if span > 0 else 0.0
            pedal_values[name] = max(0.0, min(100.0, pressed))
            self.pedal_assembly.set_percent(name, pressed)

        active_gears = [
            gear for gear, code in GEAR_CODES.items()
            if self.state["keys"].get(code, False)
        ]
        for gear, label in self.gear_labels.items():
            active = gear in active_gears
            label.setStyleSheet(
                "background: #1b9476; border-radius: 7px; color: white; font-weight: 900;"
                if active
                else "background: #253244; border-radius: 7px; color: #aebbd0; font-weight: 800;"
            )

        if len(active_gears) > 1:
            self.gear_value.setText("!")
            self.gear_detail.setText("MULTIPLE SWITCHES")
            simulator_gear = 0
        elif not active_gears:
            self.gear_value.setText("N")
            self.gear_detail.setText("NEUTRAL")
            simulator_gear = 0
        else:
            gear = active_gears[0]
            text = "R" if gear == -1 else str(gear)
            self.gear_value.setText(text)
            self.gear_detail.setText("REVERSE" if gear == -1 else f"GEAR {gear}")
            simulator_gear = gear

        self.power_handoff_simulator.set_inputs(
            throttle=pedal_values["THROTTLE"],
            clutch=pedal_values["CLUTCH"],
            gear=simulator_gear,
        )

    def _set_strength_widgets(self, strength: int) -> None:
        self._syncing_sliders = True
        try:
            self.ffb_slider.setValue(strength)
            self.settings_slider.setValue(strength)
        finally:
            self._syncing_sliders = False

        self.ffb_value.setText(f"{strength}%")
        self.settings_strength_value.setText(f"{strength}%")
        warning = (
            f"WARNING: {AUTOCENTER_WARNING_PERCENT}% and above can cause strong wheel movement. "
            "Keep the wheel mounted securely and hands clear."
            if strength >= AUTOCENTER_WARNING_PERCENT
            else ""
        )
        self.ffb_warning.setText(warning)
        self.settings_warning.setText(warning)

    def _on_strength_changed(self, strength: int) -> None:
        if self._syncing_sliders:
            return
        self._set_strength_widgets(strength)

        try:
            if self.autocenter_active:
                if self.device is None:
                    raise RuntimeError("The G27 is not connected.")
                set_autocenter_strength(self.device, strength)

            self.config.autocenter_strength_percent = strength
            save_config(self.config)
            self.statusBar().showMessage(
                f"Force-feedback strength saved: {strength}%", 2500
            )
        except (OSError, RuntimeError, ConfigError) as exc:
            QMessageBox.warning(self, "Settings could not be applied", str(exc))

    def _on_startup_preference_changed(self, enabled: bool) -> None:
        self.config.autocenter_enabled = enabled
        try:
            save_config(self.config)
            self.statusBar().showMessage(
                "Auto-center startup preference saved.", 2500
            )
        except (OSError, ConfigError) as exc:
            QMessageBox.warning(self, "Settings could not be saved", str(exc))

    def _activate_autocenter(self) -> None:
        if self.device is None:
            QMessageBox.warning(self, "G27 not connected", "Connect the G27 first.")
            return

        strength = self.config.autocenter_strength_percent
        answer = QMessageBox.warning(
            self,
            "Enable force feedback?",
            f"The G27 will apply continuous centering force at {strength}%.\n\n"
            "At high settings the wheel can move forcefully. Make sure it is "
            "securely mounted and keep hands and objects clear.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            enable_autocenter(self.device, strength)
            self.autocenter_active = True
            self.ffb_toggle.setText("DISABLE AUTO-CENTER")
            self.ffb_toggle.setStyleSheet(
                "background: #7d3540; color: white; border: 0; border-radius: 9px; padding: 10px 16px; font-weight: 750;"
            )
            self.statusBar().showMessage(
                f"Auto-center active at {strength}%.", 3000
            )
            self._refresh_hardware()
        except (OSError, RuntimeError, ValueError) as exc:
            QMessageBox.critical(self, "Force feedback error", str(exc))

    def _deactivate_autocenter(self) -> None:
        if self.device is not None:
            try:
                disable_autocenter(self.device)
            except OSError as exc:
                self.statusBar().showMessage(
                    f"Could not disable auto-center: {exc}", 5000
                )
        self.autocenter_active = False
        self.ffb_toggle.setText("ENABLE AUTO-CENTER")
        self.ffb_toggle.setStyleSheet("")
        self._refresh_hardware()

    def _toggle_autocenter(self) -> None:
        if self.autocenter_active:
            self._deactivate_autocenter()
        else:
            self._activate_autocenter()

    def _maybe_enable_saved_autocenter(self) -> None:
        if not self.config.autocenter_enabled:
            return
        if self.device is None:
            QMessageBox.information(
                self,
                "G27 not connected",
                "Auto-center is enabled in startup settings, but the G27 is not connected.",
            )
            return
        self._activate_autocenter()

    def closeEvent(self, event: Any) -> None:
        if self.autocenter_active:
            self._deactivate_autocenter()
        if self.notifier is not None:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.device is not None:
            self.device.close()
            self.device = None
        event.accept()


def main() -> None:
    try:
        app = QApplication(sys.argv)
        app.setApplicationName("G27 Garage")
        app.setOrganizationName("TaranN")
        window = GarageWindow()
        window.show()
        raise SystemExit(app.exec())
    except ConfigError as exc:
        print(f"G27 Garage configuration error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
