from PySide6.QtWidgets import (
    QGraphicsScene,
    QGraphicsView,
    QGraphicsProxyWidget,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
    QFrame,
    QLabel,
    QPushButton,
    QSizePolicy,
    QComboBox,
)
from PySide6.QtCore import Qt, Signal, QPointF, QSize
from PySide6.QtGui import QPainter, QMouseEvent, QResizeEvent
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from graphs.placement_over_time import placement_figure_for_session
from graphs.tyre_strategy import build_tyre_strategy_figure
from graphs.wet_weather_comparison import build_wet_weather_figure
from graphs.predicted_vs_actual_pitstops import build_pit_stop_comparison_figure
from graphs.predicted_vs_actual_laps import lap_comparison_figure_for_session
from graphs.ai_race_insights import build_ai_race_insights_figure
from graphs.wet_weather_comparison import build_wet_weather_figure
from graphs.graph_factory import Metric, GenericGraphFactory
from graphs.fuel_telemetry import fuel_figure_for_session
from Services.dbhandler import DBhandler
from ViewModels.sessionSelectorVM import SessionSelectorVM
from UI.Theme import theme
from UI.aiStrategyPanel import AIStrategyPanel
from UI.aiWhatIfPanel import AIWhatIfPanel
from UI.aiLiveRacePanel import AILiveRacePanel


class SearchableGraphDropdown(QComboBox):
    """Searchable dropdown for the graphs"""

    def __init__(self, graphs: list[str], parent=None):
        super().__init__(parent)
        self.setEditable(True)
        # ? Supposedly, this will stop the user from inserting their own text into it (while still searching)? It's a good check to have regardless.
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.addItems(graphs)
        self.view().setWordWrap(True)
        self.view().setTextElideMode(Qt.TextElideMode.ElideNone)
        # ? Sets the current index "out of bounds" so the default search box is empty
        self.setCurrentIndex(-1)
        # ? self.lineEdit() can return None, so this check is necessary to prevent a crash.
        line_edit = self.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("Add Graph")
        self.setFixedSize(220, 36)

        # ? Autocompleter search implementation
        completer = self.completer()
        if completer:
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

        # ? Makes it all pretty :3
        self.setStyleSheet(
            f"""
            QComboBox {{
                background-color: #21212e;
                color: {theme.primaryText};
                border-radius: 8px;
                padding: 0px 12px;
                font-weight: bold;
            }}
            QComboBox QAbstractItemView {{
                background-color: #16161f;
                color: {theme.primaryText};
                selection-background-color: {theme.info};
            }}
            """
        )


class DragHeader(QWidget):
    """Top object of the graphs, allows movement and resizing"""

    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setFixedHeight(32)
        self.setStyleSheet("""
            background-color: #3a3a3a; color: white;
            border-top-left-radius: 7px;
            border-top-right-radius: 7px;
            color: #ffffff;
            font-weight: bold;
        """)
        # ? Cursor shape that tells the user they can move this object in any direction
        self.setCursor(Qt.CursorShape.SizeAllCursor)

        # ? Sets the title of the graph in the top left. Currently looks a little janky, but it's not egregious.
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 4, 0)
        layout.addWidget(QLabel(title))
        layout.addStretch()

        # ? Close button in the top right
        self.close_btn = QPushButton("x")
        self.close_btn.setFixedSize(20, 20)
        self.close_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                color: #a0a0b0;
                border: none;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #e33d3d;
                color: #ffffff;
                border-radius: 4px;
            }
        """)
        self.close_btn.setCursor(Qt.CursorShape.ArrowCursor)
        layout.addWidget(self.close_btn)

        self._press_global = None
        self._press_item_pos = None

    def mousePressEvent(self, event: QMouseEvent):
        """Controls what happens when the mouse clicks"""
        proxy = self._proxy()
        # ? Filters to only have an effect when the LMB is pressed
        if event.button() == Qt.MouseButton.LeftButton and proxy:
            self._press_global = event.globalPosition()
            self._press_item_pos = proxy.pos()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent):
        """Controls what happens when the mouse is moved around"""
        proxy = self._proxy()
        # ? Filters to only allow movement when the mouse is pressed
        if self._press_global is not None and proxy:
            # ? Gets the change of position before and during the movement event
            delta = event.globalPosition() - self._press_global
            # ? Safeguard to handle if the proxy doesn't have a position
            if self._press_item_pos is not None:
                # ? Updates the position with the change in x and y coordinates
                proxy.setPos(self._press_item_pos + QPointF(delta.x(), delta.y()))
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent):
        """Releases the global press event when the mouse is released"""
        # ? `event` still must be passed since an event is being used, but `event` isn't being accessed in this code.
        self._press_global = None

    def _proxy(self) -> QGraphicsProxyWidget | None:
        """Helper function that returns the current widget"""
        return self.window().graphicsProxyWidget()


class ResizeGrip(QWidget):
    """Allows resizing the graphs"""

    # ? Since MatPlotLib handles resizing, we don't need to deal with the proxy objects at all, just update the size of the window.
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        self.setStyleSheet("""
            ResizeGrip {
                background-color: transparent;
                color: #555566;
            }
        """)
        self._press_global = None
        self._press_size = None

    def mousePressEvent(self, event):
        """Controls what happens when the mouse clicks"""
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition()
            self._press_size = self.window().size()
            event.accept()

    def mouseMoveEvent(self, event):
        """Controls what happens when the mouse is moved around"""
        if self._press_global is not None:
            delta = event.globalPosition() - self._press_global
            panel = self.window()
            if self._press_size is not None:
                new_w = max(
                    panel.minimumWidth(), self._press_size.width() + int(delta.x())
                )
                new_h = max(
                    panel.minimumHeight(), self._press_size.height() + int(delta.y())
                )
                panel.resize(new_w, new_h)
            event.accept()

    def mouseReleaseEvent(self, event):
        """Releases the global press event when the mouse is released"""
        # ? `event` still must be passed since an event is being used, but `event` isn't being accessed in this code.
        self._press_global = None


class GraphPanel(QFrame):
    """Embeds the header and resize handle into each graph"""

    close_requested = Signal()

    def __init__(self, title: str, canvas: QWidget, parent=None):
        super().__init__(parent)
        self.setObjectName("graphPanel")
        self.setStyleSheet("""
            #graphPanel {
                background-color: #1e1e1e;
                border: 1px solid #2a2a3c;
                border-radius: 8px;
            }
        """)
        self.setMinimumSize(300, 200)

        self.header = DragHeader(title)
        self.header.close_btn.clicked.connect(self.close_requested)

        canvas.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        canvas.setMinimumSize(1, 1)

        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch()
        grip_row.addWidget(ResizeGrip())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.header)
        layout.addWidget(canvas, 1)
        layout.addLayout(grip_row)


class GraphCanvasView(QGraphicsView):
    """Displays the view of the graph canvas"""

    def __init__(self, scene: QGraphicsScene, parent=None):
        super().__init__(scene, parent)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setStyleSheet("background-color: #16161f; border: none;")
        self._overlay = None
        self.on_graph_pressed = None

    def set_overlay(self, widget: QWidget):
        self._overlay = widget
        self._position_overlay()

    def resizeEvent(self, event: QResizeEvent):
        super().resizeEvent(event)
        self._position_overlay()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        item = self.itemAt(event.position().toPoint())
        while item is not None and not isinstance(item, QGraphicsProxyWidget):
            item = item.parentItem()
        if item is not None and self.on_graph_pressed is not None:
            self.on_graph_pressed(item)
        super().mousePressEvent(event)

    def _position_overlay(self):
        if self._overlay is None:
            return
        margin = 16
        # ? This is necessary to exclude the scroll bars that appear on screen.
        vp = self.viewport().geometry()
        self._overlay.move(
            vp.right() - self._overlay.width() - margin + 1, vp.top() + margin
        )
        self._overlay.raise_()


class GraphCanvasContainer(QWidget):
    """The container that holds all the graphs"""

    def __init__(self, session_selector: SessionSelectorVM, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.dbhandler = DBhandler()

        self.current_session_id = session_selector.currentSessionID
        session_selector.currentSessionIDChanged.connect(self._onSessionChanged)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.scene = QGraphicsScene(self)
        self.scene.setSceneRect(-2000, -2000, 4000, 4000)
        self.view = GraphCanvasView(self.scene)
        self.view.on_graph_pressed = self._bring_to_front
        layout.addWidget(self.view)

        self.empty_label = QLabel(
            "Select a graph from the dropdown to start analyzing session data.",
            self.view,
        )
        self.empty_label.setStyleSheet("""
            color: #a0a0b0;
            font-size: 18px;
            font-weight: bold;
            background-color: transparent;
        """)
        self.empty_label.adjustSize()

        self.active_graphs: dict[str, QGraphicsProxyWidget] = {}
        self._z_counter = 0

        # ! Graphs can be put in here following this format IFF they're implemented with FigureCanvasQTAgg in mind (like the Placement over Time graph is)
        # selects current race in the sessionSelector
        self.graph_factories = {
            "Tyre Strategy by Driver": lambda: FigureCanvasQTAgg(
                build_tyre_strategy_figure(self.current_session_id)
            ),
            "Placement over Time": lambda: FigureCanvasQTAgg(
                placement_figure_for_session(self.current_session_id)
            ),
            "Fuel Consumption (Telemetry)": lambda: FigureCanvasQTAgg(
                fuel_figure_for_session(self.current_session_id, self.dbhandler)
            ),
            "Predicted vs Actual Pit Stops": lambda: FigureCanvasQTAgg(
                build_pit_stop_comparison_figure(self.current_session_id)[0]
            ),
            "Predicted vs Actual Lap Times": lambda: FigureCanvasQTAgg(
                lap_comparison_figure_for_session(self.current_session_id, self.dbhandler)
            ),
            "AI Pit Stop Strategy": lambda: AIStrategyPanel(self.current_session_id),
            "AI Race Strategy What-If Simulator": lambda: AIWhatIfPanel(
                self.current_session_id
            ),
            "AI Live Race Scenario Simulator": lambda: AILiveRacePanel(
                self.current_session_id, dbhandler=self.dbhandler
            ),
            "AI Pre-Race Predictions vs Actual": lambda: FigureCanvasQTAgg(
                build_ai_race_insights_figure(
                    self.current_session_id, dbhandler=self.dbhandler
                )[0]
            ),
            "Wet-Weather Driver Comparison": lambda: FigureCanvasQTAgg(
                build_wet_weather_figure(self.current_session_id)
            ),
        }

        # ? This handles populating generic graphs into the graphs list.

        self.generic = GenericGraphFactory(self.dbhandler)
        for metric in Metric:
            self.graph_factories[f"Generic: {metric.spec.label}"] = lambda m=metric: (
                FigureCanvasQTAgg(self.generic.build(m, self.current_session_id))
            )

        self.dropdown = SearchableGraphDropdown(list(self.graph_factories), self.view)
        self.view.set_overlay(self.dropdown)
        self.dropdown.textActivated.connect(self._on_graph_selected)

        self._update_empty_state()

    def add_graph(
        self,
        graph_id: str,
        canvas: QWidget,
        x: float,
        y: float,
        size: QSize = QSize(800, 500),
    ):
        if graph_id in self.active_graphs:
            return

        panel = GraphPanel(graph_id, canvas)
        panel.resize(size)
        panel.close_requested.connect(lambda gid=graph_id: self.remove_graph(gid))

        proxy = QGraphicsProxyWidget()
        proxy.setWidget(panel)
        proxy.setPos(x, y)
        self.scene.addItem(proxy)
        self.active_graphs[graph_id] = proxy
        self._bring_to_front(proxy)
        self._update_empty_state()

    def remove_graph(self, graph_id: str):
        proxy = self.active_graphs.pop(graph_id, None)
        if proxy:
            self.scene.removeItem(proxy)
            proxy.deleteLater()
        self._update_empty_state()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_empty_state()

    def _bring_to_front(self, proxy):
        # ? Prevents the z-value from incrementing too high.
        if self._z_counter > 0 and proxy.zValue() == self._z_counter:
            return
        self._z_counter += 1
        proxy.setZValue(self._z_counter)

    def _on_graph_selected(self, name: str):
        factory = self.graph_factories.get(name)
        if factory is not None and name not in self.active_graphs:
            # ? These numbers *should* put it near the top left of wherever the user is looking at currently
            spot = self.view.mapToScene(40, 70)
            # ? This will cascade them if the user clicks a bunch of graphs on at once
            offset = 30 * len(self.active_graphs)
            self.add_graph(name, factory(), spot.x() + offset, spot.y() + offset)

        self.dropdown.setCurrentIndex(-1)
        self.dropdown.clearEditText()

    def _onSessionChanged(self, session_id: int) -> None:
        self.current_session_id = session_id
        proxy = self.active_graphs.get("AI Pit Stop Strategy")
        if proxy is not None:
            container = proxy.widget()
            strategy = (
                container.findChild(AIStrategyPanel) if container is not None else None
            )
            if strategy is not None:
                strategy.set_session(session_id)

        what_if_proxy = self.active_graphs.get("AI Race Strategy What-If Simulator")
        if what_if_proxy is not None:
            container = what_if_proxy.widget()
            simulator = (
                container.findChild(AIWhatIfPanel) if container is not None else None
            )
            if simulator is not None:
                simulator.set_session(session_id)

        live_proxy = self.active_graphs.get("AI Live Race Scenario Simulator")
        if live_proxy is not None:
            container = live_proxy.widget()
            live_panel = (
                container.findChild(AILiveRacePanel) if container is not None else None
            )
            if live_panel is not None:
                live_panel.set_session(session_id)

    # TODO: For some reason, on startup, the label ends up in the middle left of the view? I'm not really sure what the deal is.
        wet_proxy = self.active_graphs.get(
            "Wet-Weather Driver Comparison"
        )
        if wet_proxy is not None:
            container = wet_proxy.widget()
            canvas = (
                container.findChild(FigureCanvasQTAgg)
                if container is not None else None
            )
            if canvas is not None:
                new_figure = build_wet_weather_figure(session_id)
                canvas.figure = new_figure
                new_figure.set_canvas(canvas)
                canvas.draw_idle()

    # TODO: For some reason, on startup, the label ends up in the middle left of the view? I'm not really sure what the deal is.
    # TODO:     I'm ignoring it, but it might be something to look at later.
    def _update_empty_state(self):
        is_empty = len(self.active_graphs) == 0
        self.empty_label.setVisible(is_empty)
        if is_empty:
            vp_rect = self.view.viewport().rect()
            label_size = self.empty_label.size()
            x = (vp_rect.width() - label_size.width()) // 2
            y = (vp_rect.height() - label_size.height()) // 2
            self.empty_label.move(x, y)
            self.empty_label.raise_()
