"""Interactive step-by-step walkthrough guides for DOE and Reliability workflows."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
)

from xyplane.ui import theme

AUTO_ADVANCE_MS = 3200

GUIDES = {
    "doe": {
        "label": "DOE · Full Factorial",
        "steps": (
            {
                "title": "1. Define Factors",
                "menu": "DOE ▸ Create Design ▸ Full Factorial…",
                "summary": (
                    "Set the number of factors (3), factor names (Temp, Press, Time), "
                    "and low/high levels in the Analysis panel before creating the run table."
                ),
                "file": "doe-step1.png",
            },
            {
                "title": "2. Record Responses",
                "menu": "Apply ▸ Fill Response Column",
                "summary": (
                    "Click Apply to build the 8-run Full Factorial table in a new Book, "
                    "then enter your measured Response values for each run."
                ),
                "file": "doe-step2.png",
            },
            {
                "title": "3. Factorial ANOVA",
                "menu": "DOE ▸ Analyze ▸ Factorial…",
                "summary": (
                    "Run Factorial Analysis on Response to compute factor effects, "
                    "coefficients, p-values, ANOVA sums of squares, and R-Square."
                ),
                "file": "doe-step3.png",
            },
            {
                "title": "4. Effects Pareto",
                "menu": "DOE ▸ Plots ▸ Effects Pareto…",
                "summary": (
                    "Visualize standardized factor and interaction effects against the "
                    "significance reference line—ready for direct Properties styling and export."
                ),
                "file": "doe-step4.png",
            },
        ),
    },
    "reliability": {
        "label": "Reliability · Weibull Life",
        "steps": (
            {
                "title": "1. Prepare Life Data",
                "menu": "Book ▸ Time + Censor Columns",
                "summary": (
                    "Enter failure/suspension times (Hours) and an optional censor indicator "
                    "column (0 or blank = failure, 1 = right-censored unit)."
                ),
                "file": "rel-step1.png",
            },
            {
                "title": "2. Configure Weibull",
                "menu": "Reliability ▸ Life Data ▸ Weibull Analysis…",
                "summary": (
                    "Choose Time and Censor columns, estimation method (MLE or Rank Regression), "
                    "confidence level, and B-life percentiles (such as B10)."
                ),
                "file": "rel-step2.png",
            },
            {
                "title": "3. Life Parameters",
                "menu": "Apply ▸ Parameter & B-Life Table",
                "summary": (
                    "Apply generates a structured result sheet with shape (beta), scale (eta), "
                    "log-likelihood, AIC/BIC, MTTF, and 95% confidence limits."
                ),
                "file": "rel-step3.png",
            },
            {
                "title": "4. Probability Plot",
                "menu": "Reliability ▸ Plots ▸ Probability Plot…",
                "summary": (
                    "Inspect the Weibull probability line, plotted failure times, and upper/lower "
                    "confidence bounds in a publication-scale Graph tab."
                ),
                "file": "rel-step4.png",
            },
        ),
    },
}


def guides_dir():
    """Return the folder holding the guide screenshots (bundled or repo docs)."""
    bundled = theme.ROOT / "guides"
    if bundled.is_dir():
        return bundled
    return theme.ROOT / "docs" / "img" / "guides"


class GuidesDialog(QDialog):
    """Modal walkthrough dialog with animated auto-advance and clickable step navigation."""

    def __init__(self, parent=None, topic=None, autoplay=True):
        super().__init__(parent)
        self.setWindowTitle("DOE & Reliability Guides")
        self.setMinimumSize(920, 660)
        self._topic = topic if topic in GUIDES else "doe"
        self._step = 0
        self._playing = bool(autoplay)
        self._pixmap = None

        self._timer = QTimer(self)
        self._timer.setInterval(AUTO_ADVANCE_MS)
        self._timer.timeout.connect(self.next_step)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # Top bar: topic selector + play/pause toggle
        top = QHBoxLayout()
        top.setSpacing(8)
        self._topic_group = QButtonGroup(self)
        self._topic_group.setExclusive(True)
        self._topic_buttons = {}
        for tid, spec in GUIDES.items():
            btn = QPushButton(spec["label"])
            btn.setCheckable(True)
            btn.setStyleSheet(
                f"QPushButton {{ border: 1px solid {theme.LINE2}; border-radius: 4px;"
                f" padding: 6px 14px; background: {theme.WORK}; color: {theme.INK}; font-weight: 600; }}"
                f"QPushButton:checked {{ background: {theme.ACCENT_BG}; border-color: {theme.ACCENT}; color: {theme.INK}; }}"
            )
            btn.clicked.connect(lambda _=False, t=tid: self.set_topic(t))
            self._topic_group.addButton(btn)
            self._topic_buttons[tid] = btn
            top.addWidget(btn)
        top.addStretch(1)

        self.play_button = QPushButton("Pause" if self._playing else "Play")
        self.play_button.setMinimumWidth(84)
        self.play_button.clicked.connect(lambda: self.set_playing(not self._playing))
        top.addWidget(self.play_button)
        root.addLayout(top)

        # Center framed screenshot stage
        stage = QFrame()
        stage.setFrameShape(QFrame.StyledPanel)
        stage.setStyleSheet(f"QFrame {{ background: {theme.WORK}; border: 1px solid {theme.LINE2}; border-radius: 4px; }}")
        stage_layout = QVBoxLayout(stage)
        stage_layout.setContentsMargins(6, 6, 6, 6)

        self.image_label = QLabel()
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.image_label.setMinimumSize(640, 380)
        stage_layout.addWidget(self.image_label, 1)
        root.addWidget(stage, 1)

        # Step selector buttons (1..4)
        steps_row = QHBoxLayout()
        steps_row.setSpacing(6)
        self._step_group = QButtonGroup(self)
        self._step_group.setExclusive(True)
        self._step_buttons = []
        for idx in range(4):
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setStyleSheet(
                f"QPushButton {{ border: 1px solid {theme.LINE2}; border-radius: 4px;"
                f" padding: 6px 10px; background: {theme.PANEL}; color: {theme.TEXT2}; text-align: left; }}"
                f"QPushButton:checked {{ background: {theme.ACCENT_BG}; border-color: {theme.ACCENT};"
                f" color: {theme.INK}; font-weight: 600; }}"
            )
            btn.clicked.connect(lambda _=False, i=idx: self.set_step(i))
            self._step_group.addButton(btn, idx)
            self._step_buttons.append(btn)
            steps_row.addWidget(btn, 1)
        root.addLayout(steps_row)

        # Info strip: menu badge + concise description
        info = QFrame()
        info.setStyleSheet(f"QFrame {{ background: {theme.PANEL}; border: 1px solid {theme.LINE}; border-radius: 4px; }}")
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(12, 10, 12, 10)
        info_layout.setSpacing(4)

        self.menu_label = QLabel()
        self.menu_label.setStyleSheet(
            f"font-family: Consolas, Menlo, monospace; font-size: 12px; font-weight: 600; color: {theme.ACCENT}; border: 0;"
        )
        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(f"color: {theme.INK}; font-size: 13px; border: 0;")
        info_layout.addWidget(self.menu_label)
        info_layout.addWidget(self.summary_label)
        root.addWidget(info)

        # Footer controls
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.prev_button = QPushButton("Previous")
        self.prev_button.clicked.connect(self.prev_step)
        self.next_button = QPushButton("Next")
        self.next_button.clicked.connect(self.next_step)
        self.counter_label = QLabel()
        self.counter_label.setStyleSheet(f"color: {theme.TEXT2};")
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(self.prev_button)
        footer.addWidget(self.next_button)
        footer.addSpacing(8)
        footer.addWidget(self.counter_label)
        footer.addStretch(1)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        self._apply_state()
        if self._playing:
            self._timer.start()

    @property
    def topic(self):
        return self._topic

    @property
    def step_index(self):
        return self._step

    @property
    def is_playing(self):
        return self._playing

    def set_topic(self, topic_id):
        if topic_id not in GUIDES:
            return
        self._topic = topic_id
        self._step = 0
        self._restart_timer_if_playing()
        self._apply_state()

    def set_step(self, index):
        steps = GUIDES[self._topic]["steps"]
        self._step = max(0, min(int(index), len(steps) - 1))
        self._restart_timer_if_playing()
        self._apply_state()

    def next_step(self):
        steps = GUIDES[self._topic]["steps"]
        self._step = (self._step + 1) % len(steps)
        self._restart_timer_if_playing()
        self._apply_state()

    def prev_step(self):
        steps = GUIDES[self._topic]["steps"]
        self._step = (self._step - 1) % len(steps)
        self._restart_timer_if_playing()
        self._apply_state()

    def set_playing(self, playing):
        self._playing = bool(playing)
        if self._playing:
            self._timer.start()
        else:
            self._timer.stop()
        self.play_button.setText("Pause" if self._playing else "Play")

    def _restart_timer_if_playing(self):
        if self._playing:
            self._timer.start()

    def _apply_state(self):
        spec = GUIDES[self._topic]
        steps = spec["steps"]
        step = steps[self._step]

        for tid, btn in self._topic_buttons.items():
            btn.setChecked(tid == self._topic)

        for idx, btn in enumerate(self._step_buttons):
            if idx < len(steps):
                btn.setText(steps[idx]["title"])
                btn.setChecked(idx == self._step)
                btn.setVisible(True)
            else:
                btn.setVisible(False)

        self.menu_label.setText(step["menu"])
        self.summary_label.setText(step["summary"])
        self.counter_label.setText(f"Step {self._step + 1} of {len(steps)}")
        self.play_button.setText("Pause" if self._playing else "Play")

        img_path = guides_dir() / step["file"]
        pix = QPixmap(str(img_path)) if img_path.is_file() else QPixmap()
        if pix.isNull():
            self._pixmap = None
            self.image_label.setPixmap(QPixmap())
            self.image_label.setText(f"Guide screenshot missing: {img_path.name}")
        else:
            self._pixmap = pix
            self.image_label.setText("")
            self._update_scaled_pixmap()

    def _update_scaled_pixmap(self):
        if self._pixmap is None or self._pixmap.isNull():
            return
        avail = self.image_label.size()
        if avail.width() <= 10 or avail.height() <= 10:
            return
        self.image_label.setPixmap(
            self._pixmap.scaled(avail, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scaled_pixmap()

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)

    def done(self, result):
        self._timer.stop()
        super().done(result)
