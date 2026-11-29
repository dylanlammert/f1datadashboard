"""Interactive lap-by-lap weather and pit strategy race outlook panel."""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QSpinBox,
    QDoubleSpinBox, QPushButton, QScrollArea, QTabWidget, QSlider, QTableWidget, QTableWidgetItem, QHeaderView,
)
from PySide6.QtCore import Qt
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg

from ML.live_race_simulator import (
    PIT_OPTIONS, WEATHER_OPTIONS, pretrained_position_prior, simulate_race,
)
from graphs.live_race_outlook import build_live_race_outlook_figure


class AILiveRacePanel(QWidget):
    """Read-only historical simulation based on laps already completed."""

    def __init__(self, session_id=0, dbhandler=None, parent=None):
        super().__init__(parent)
        if dbhandler is None:
            raise ValueError("Pass the existing DBhandler from Data Analysis")
        self.setMinimumHeight(450)
        self.dbhandler = dbhandler
        self.race_data = None
        self.ai_prior = {}
        self.ai_prior_status = "unavailable"
        self.session_id = 0
        self.canvas = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(7)
        title = QLabel("AI RACE SCENARIO SIMULATOR")
        title.setObjectName("liveTitle")
        layout.addWidget(title)
        self.status = QLabel("Choose a race to start.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Lap"))
        self.lap = QSpinBox()
        self.lap.setRange(1, 1)
        self.lap.setMinimumWidth(90)
        self.lap.setKeyboardTracking(False)
        row1.addWidget(self.lap)
        row1.addWidget(QLabel("Weather for remaining laps"))
        self.weather = QComboBox()
        self.weather.addItems(WEATHER_OPTIONS)
        row1.addWidget(self.weather, 1)
        layout.addLayout(row1)
        self.lap_slider = QSlider(Qt.Orientation.Horizontal)
        self.lap_slider.setRange(1, 1)
        self.lap_slider.setTracking(False)
        layout.addWidget(self.lap_slider)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Driver"))
        self.driver = QComboBox()
        row2.addWidget(self.driver)
        row2.addWidget(QLabel("Driver's next pit"))
        self.strategy = QComboBox()
        self.strategy.addItems(PIT_OPTIONS)
        row2.addWidget(self.strategy, 1)
        layout.addLayout(row2)

        row3 = QHBoxLayout()
        row3.addWidget(QLabel("Pit lap"))
        self.pit_lap = QSpinBox()
        self.pit_lap.setRange(2, 2)
        row3.addWidget(self.pit_lap)
        row3.addWidget(QLabel("Pit loss (s)"))
        self.pit_loss = QDoubleSpinBox()
        self.pit_loss.setRange(0, 120)
        self.pit_loss.setDecimals(1)
        self.pit_loss.setValue(22.0)
        row3.addWidget(self.pit_loss)
        self.run_button = QPushButton("Simulate")
        row3.addWidget(self.run_button, 1)
        layout.addLayout(row3)

        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(190)
        self.tabs.setStyleSheet(
            "QTabWidget::pane { border: 1px solid #45455c; }"
            "QTabBar::tab { background: #292936; color: white;"
            " padding: 8px 16px; }"
            "QTabBar::tab:selected { background: #168e85; }"
        )
        layout.addWidget(self.tabs, 1)

        self.graph_tab = QWidget()
        self.graph_tab_layout = QVBoxLayout(self.graph_tab)
        self.graph_tab_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.graph_tab, "Outlook Graph")

        self.chart_scroll = QScrollArea()
        self.chart_scroll.setWidgetResizable(True)
        self.chart_scroll.setMinimumHeight(160)
        self.chart_scroll.setStyleSheet(
            "QScrollArea { border: none; background: #1e1e1e; }"
        )
        self.graph_tab_layout.addWidget(self.chart_scroll)
        self.table_tab = QWidget()
        self.table_tab_layout = QVBoxLayout(self.table_tab)
        self.table_tab_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs.addTab(self.table_tab, "Driver Results")

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Driver", "Now", "Baseline", "Scenario", "Gain", "Tyres", "Time change",
        ])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(160)
        self.table_tab_layout.addWidget(self.table)

        note = QLabel(
            "Illustrative scenario, not a calibrated rain predictor. "
            "Only the selected driver's pit strategy changes. Rivals retain their current tyres. "
            "Baseline uses recorded conditions at the selected lap."
        )
        note.setWordWrap(True)
        note.setObjectName("liveNote")
        layout.addWidget(note)

        self.setStyleSheet("""
            AILiveRacePanel { background-color: #1e1e1e; color: #eeeeee; }
            QLabel { color: #eaeaea; font-size: 12px; }
            QLabel#liveTitle { color: #50dfca; font-weight: bold; font-size: 18px; }
            QLabel#liveNote { color: #a8a8b7; font-size: 10px; }
            QComboBox, QSpinBox, QDoubleSpinBox {
                background: #292936; color: white; padding: 5px;
                border: 1px solid #45455c; border-radius: 5px;
            }
            QPushButton { background: #168e85; color: white; font-weight: bold;
                border: none; border-radius: 5px; padding: 7px; }
            QTableWidget { background: #252533; color: white;
                alternate-background-color: #30303d; gridline-color: #353547; }
            QHeaderView::section { background: #343444; color: white; padding: 4px; }
        """)
        self.table.setAlternatingRowColors(True)
        self.lap.valueChanged.connect(self._update_pit_range)
        self.lap.valueChanged.connect(self.lap_slider.setValue)
        self.lap_slider.valueChanged.connect(self.lap.setValue)
        self.lap.valueChanged.connect(lambda value: self.run_simulation())
        self.run_button.clicked.connect(self.run_simulation)
        self.set_session(session_id)

    def _update_pit_range(self, value):
        limit = int(self.race_data["race"]["total_laps"]) if self.race_data else 2
        self.pit_lap.setRange(min(limit, value + 1), limit)
        if self.race_data:
            active = sorted(self.race_data["laps"].loc[
                self.race_data["laps"]["lap_number"].eq(value), "driver"
            ].dropna().astype(str).unique())
            chosen = self.driver.currentText()
            self.driver.blockSignals(True)
            self.driver.clear()
            self.driver.addItems(active)
            if chosen in active:
                self.driver.setCurrentText(chosen)
            self.driver.blockSignals(False)

    def set_session(self, session_id):
        self.session_id = int(session_id or 0)
        self.race_data = None
        self.ai_prior = {}
        self.ai_prior_status = "unavailable"
        self.table.setRowCount(0)
        if self.canvas is not None:
            old = self.chart_scroll.takeWidget()
            if old is not None:
                old.deleteLater()
            self.canvas = None
        if not self.session_id:
            self.status.setText("Select a race on Home to begin.")
            return
        try:
            data = self.dbhandler.getRaceSimulationInput(self.session_id)
            total = int(data["race"]["total_laps"])
            if total < 2 or data["laps"].empty:
                raise ValueError("The race needs at least two recorded laps")
            self.race_data = data
            self.ai_prior, self.ai_prior_status = pretrained_position_prior(
                self.session_id, self.dbhandler
            )
            self.lap.blockSignals(True)
            self.lap.setRange(1, total - 1)
            self.lap.setValue(min(20, max(1, total // 2)))
            self.lap.blockSignals(False)
            self.lap_slider.blockSignals(True)
            self.lap_slider.setRange(1, total - 1)
            self.lap_slider.setValue(self.lap.value())
            self.lap_slider.blockSignals(False)
            self._update_pit_range(self.lap.value())
            self.weather.setCurrentIndex(0)
            self.strategy.setCurrentIndex(0)
            self.status.setText(f"{data['race']['event_name']} | {total} laps")
            self.run_simulation()
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            self.status.setText(f"Race simulator unavailable: {exc}")

    def run_simulation(self):
        if self.race_data is None:
            return
        try:
            frame = simulate_race(
                self.race_data, self.lap.value(), self.weather.currentText(),
                self.driver.currentText(), self.strategy.currentText(),
                self.pit_lap.value(), self.pit_loss.value(),
                ai_prior=self.ai_prior,
            )
            figure = build_live_race_outlook_figure(frame)
            new_canvas = FigureCanvasQTAgg(figure)
            new_canvas.setMinimumHeight(max(500, len(frame) * 29 + 120))
            old = self.chart_scroll.takeWidget()
            if old is not None:
                old.deleteLater()
            self.canvas = new_canvas
            self.chart_scroll.setWidget(new_canvas)
            self.table.setRowCount(len(frame))
            for i, (_, r) in enumerate(frame.iterrows()):
                tyre_text = r["tyre"] if r["tyre"] == r["forecast_tyre"] else f"{r['tyre']} > {r['forecast_tyre']}"
                values = (
                    r["driver"], f"P{r['current_position']}",
                    f"P{r['baseline_position']}", f"P{r['scenario_position']}",
                    f"{r['gain_vs_baseline']:+d}", tyre_text,
                    f"{r['estimated_time_change_s']:+.1f}s",
                )
                for j, value in enumerate(values):
                    self.table.setItem(i, j, QTableWidgetItem(str(value)))
            observation = frame.attrs["recorded_weather"]
            self.status.setText(
                f"Lap {frame.attrs['lap']}/{frame.attrs['total_laps']} | "
                f"Recorded: {observation} | Scenario: {frame.attrs['scenario_weather']} | "
                f"{len(frame)} active drivers | AI prior: "
                f"{self.ai_prior_status if frame.attrs['ai_prior_used'] else 'pace only'}"
            )
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            self.status.setText(f"Unable to simulate: {exc}")
