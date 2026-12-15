import sys
import traceback
# work around for getting the login to work with the buildable file
if getattr(sys, "frozen", False) and "-m" in sys.argv:
    from fastf1.__main__ import main as fastf1_cli

    sys.argv = ["fastf1", *sys.argv[sys.argv.index("-m") + 2:]]
    fastf1_cli()
    sys.exit()

from pathlib import Path
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget, QMessageBox
from PySide6.QtWidgets import (
    QHBoxLayout,
    QWidget,
    QVBoxLayout,
    QPushButton,
    QFrame,
    QLabel,
)
from PySide6.QtGui import QPalette, Qt
from PySide6.QtCore import QSettings, QTimer, QThreadPool

from UI.home import HomePage
from UI.dataAnalysisPage import GraphCanvasContainer
from UI.driverProfiles import DriverProfiles
from UI.login import LoginPage
from UI.tutorial import TutorialOverlay, TutorialStep

# Import VMs
"""
NOTE: are we placing these to 'high' are we allowing too many objects to view these VM's
"""
from ViewModels.driverProfilesVM import DriverProfilesViewModel
from ViewModels.raceSimulationVM import PlayControlsVM
from ViewModels.trackStatusVM import TrackStatusVM
from ViewModels.sessionSelectorVM import SessionSelectorVM
from ViewModels.connectivityVM import ConnectivityVM
from ViewModels.driverStandingsVM import (
    FocusDriverVM,
    DriverStandingsViewModel,
    BlockLoaderWorkerSignals,
)

# import dbhandler
from Services.dbhandler import DB_PATH
from Services.database import create_schema
from Services.api_handler import GetRaceWorker, TokenCheckWorker

# font styles
from UI.Theme import DayTheme


def _show_exception_dialog(exc_type, exc_value, exc_traceback):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return

    details = "".join(
        traceback.format_exception(exc_type, exc_value, exc_traceback)
    )
    app = QApplication.instance()
    if app is None:
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return

    QMessageBox.critical(
        None,
        "F1 Data Analysis encountered an error",
        f"{exc_type.__name__}: {exc_value}\n\nThe application may need to be restarted.",
    )
    sys.stderr.write(details)


sys.excepthook = _show_exception_dialog



"""
Global Vars
"""
theme = DayTheme()
currentPageIndex = 0
backgroundColor = "#1A1A1A"
"""
@brief This is is the class describing UI components of the main window
        launched on startup
"""


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("F1 Data Analysis")
        # instantiate the VMs
        self.blockLoaderSignals = BlockLoaderWorkerSignals()
        self.conectivityVM = ConnectivityVM()
        self.driverProfilesVM = DriverProfilesViewModel()
        self.sessionSelectorVM = SessionSelectorVM(
            conectivityModel=self.conectivityVM, signals=self.blockLoaderSignals
        )
        self.playControlsVM = PlayControlsVM(sessionSelectorVM=self.sessionSelectorVM)
        self.trackStatusVM = TrackStatusVM(
            playControlsVM=self.playControlsVM, sessionSelectorVM=self.sessionSelectorVM
        )
        self.focusDriverVM = FocusDriverVM(
            signals=self.blockLoaderSignals,
            playControlsVM=self.playControlsVM,
            sessionSelectorVM=self.sessionSelectorVM,
        )
        self.driverStandingsVM = DriverStandingsViewModel(
            playControlsVM=self.playControlsVM,
            signals=self.blockLoaderSignals,
            focusDriverVM=self.focusDriverVM,
            sessionSelectorVM=self.sessionSelectorVM,
        )

        # when the sessionID changes you need to clear previously stored data
        self.sessionSelectorVM.currentSessionIDChanged.connect(self.__refreshData)
        # set the main container
        mainContainer = QWidget()
        self.setCentralWidget(mainContainer)
        # initialize all view models
        # create initialize track status view model
        # self.monitorTrackStatus = TrackStatusVM()
        # make the layout horizontal
        mainContainerLayout = QHBoxLayout(mainContainer)

        # create the stack for the different pages
        self.stack = QStackedWidget()

        # create the main elements and pass down the switch page function
        self.sidebar = Sidebar(
            self.switch_page, self.conectivityVM, self.sessionSelectorVM
        )
        self.sidebar.helpButton.clicked.connect(self.startTutorial)
        # changed the 1st self to try to pass down currentPageIndx
        self.home = HomePage(
            trackStatusViewModel=self.trackStatusVM,
            playControlsViewModel=self.playControlsVM,
            sessionSelectorViewModel=self.sessionSelectorVM,
            conectivityViewModel=self.conectivityVM,
            driverStandingsVM=self.driverStandingsVM,
            focusDriverVM=self.focusDriverVM,
        )
        self.settings = GraphCanvasContainer(session_selector=self.sessionSelectorVM)
        # Removed the dbHandler object since the UI shouldn't be exposed to it (traditionally). If there's a reason it was here,
        self.driverProfiles = DriverProfiles(self.driverProfilesVM)

        # add the pages to the stack
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.settings)
        self.stack.addWidget(self.driverProfiles)

        # add the sidebar and stack to the maincontainerlayout
        mainContainerLayout.addWidget(self.sidebar)
        mainContainerLayout.addWidget(self.stack)

        # run the token check
        self.refreshLoginButton()

    """
    @brief this function changes the current index of the stack to
           change the current widget being shown
    """

    def __refreshData(self):
        print(f"{theme.redColor} clearing stored data {theme.resetColor}")
        self.driverStandingsVM.clearData()
        self.focusDriverVM.clearData()

    def switch_page(self, index):
        self.playControlsVM.togglePlay(toggleValue=False)
        self.stack.setCurrentIndex(index)

    # NOTE: could fix this to use less lines
    def refreshLoginButton(self):
        worker = TokenCheckWorker()
        worker.signal.finished_signal.connect(self._applyLoginStatus)
        QThreadPool.globalInstance().start(worker)

    def _applyLoginStatus(self, valid):
        if valid is None:
            valid = False
        self.sidebar.loginButton.setVisible(not valid)
        self.sessionSelectorVM.userLoggedIn = valid
        self.sessionSelectorVM.onLoggedIn(valid)

    def bootstrapInitialRace(self):
        worker = GetRaceWorker(2026, "Japanese Grand Prix", "R")
        worker.signal.finished_signal.connect(self._initialRaceLoaded)
        worker.signal.failed_signal.connect(self._initialRaceFailed)
        QThreadPool.globalInstance().start(worker)

    def _initialRaceLoaded(self, _session_id):
        self.sessionSelectorVM.refreshLocalSessions()

    def _initialRaceFailed(self, error):
        QMessageBox.warning(
            self,
            "Initial race unavailable",
            "The application opened, but the initial race could not be downloaded.\n\n"
            f"{error}\n\nYou can retry by selecting a race after connecting to the internet.",
        )

    def buildTutorialSteps(self) -> list[TutorialStep]:
        return [
            TutorialStep("Welcome!", "This quick tour shows you around. Use Next/Back or the arrow keys, and Esc to skip.",
                     before=lambda: self.switch_page(0)),
            TutorialStep("Navigation", "Switch between the race simulation, graphs, and driver profiles here.",
                        target=lambda: self.sidebar),
            TutorialStep("Pick a session", "Choose a year and event. Online sessions need an F1TV login (the Login box above).",
                        target=lambda: self.home.sessionFrame),
            TutorialStep("Race simulation", "Cars move around the track using F1TV data.",
                        target=lambda: self.home.driverSimFrame),
            TutorialStep("Playback controls", "Play/pause, change speed, or drag the scrubber. S and F mark the race start and finish.",
                        target=lambda: self.home.driverSimFrame.playControlsUI),
            TutorialStep("Driver standings", "Click up to two drivers to focus them and see their live telemetry.",
                        target=lambda: self.home.driverStandingsFrame),
            TutorialStep("Telemetry", "Speed, gear, RPM, throttle, brakes and DRS for your focused drivers.",
                        target=lambda: self.home.driverTelemetryCards[0]),
            TutorialStep("Data analysis", "Add graphs from this dropdown. Drag them by the header and resize from the corner.",
                        target=lambda: self.settings.dropdown,
                        before=lambda: self.switch_page(1)),
            TutorialStep("Driver profiles", "Click a driver for their bio and stats. Try toggling career/seasonal mode and comparing drivers for further data.",
                        target=lambda: self.driverProfiles.nav_bar,
                        before=lambda: self.switch_page(2)),
            TutorialStep("You're set!", "Reopen this tour anytime with the Help button at the bottom of the sidebar.",
                        before=lambda: self.switch_page(0)),
        ]

    def startTutorial(self):
        # ? Checks if the tutorial is already running
        if getattr(self, "tutorial", None) is not None:
            return
        self.tutorial = TutorialOverlay(self.centralWidget(), self.buildTutorialSteps())
        self.tutorial.finished.connect(self._onTutorialFinished)
        self.tutorial.start()

    def _onTutorialFinished(self):
        self.tutorial = None
        QSettings().setValue("tutorial/completed", True)
        self.switch_page(0)


"""
@brief Create a sidebar menu that appears on the left side of the screen
@param utilize the QWidget super class to handle the initialization
@notes change the button creation, you are basically making the same button 
       over and over again just change to a function or smth
"""


class Sidebar(QFrame):
    def __init__(self, switch_page, connectivityVM, sessionSelectorVM):
        super().__init__()
        self.setFixedWidth(150)
        # self.setMaximumWidth(150)
        # self.setMinimumWidth(40)
        self.setAutoFillBackground(True)
        self.setBackgroundRole(QPalette.ColorRole.Base)
        self.setStyleSheet(
            f"""
                background-color: {backgroundColor};
                border-radius: 12px;        
            """
        )

        self.layout = QVBoxLayout(self)
        # self.layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.loginButton = LoginButton(
            connectivityVM=connectivityVM, sessionSelectorVM=sessionSelectorVM
        )
        self.layout.addWidget(self.loginButton)

        self.homeBtn = QPushButton("Home")
        self.analysisBtn = QPushButton("Data Analysis")
        self.profilesBtn = QPushButton("Driver Profiles")
        for btn, idx in ((self.homeBtn, 0), (self.analysisBtn, 1), (self.profilesBtn, 2)):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(lambda _=False, i=idx: switch_page(i))
            self.layout.addWidget(btn)

        self.layout.addStretch(1)

        self.helpButton = QPushButton("? Help")
        self.helpButton.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.layout.addWidget(self.helpButton)

    def removeLoginButton(self):
        self.layout.removeWidget(self.loginButton)
        self.loginButton.deleteLater()
        return

    """
    @brief styling function to add a background color to current page
    """

    def updateHightlight(self):
        print("update button highlight")


class LoginButton(QFrame):
    def __init__(
        self, connectivityVM: ConnectivityVM, sessionSelectorVM=SessionSelectorVM
    ):
        super().__init__()
        sectionLayout = QVBoxLayout(self)
        self.connectivityVM = connectivityVM
        self.sessionSelector = sessionSelectorVM
        self.loginStatus: str = "login to F1TV to access online sessions"

        self.setObjectName("loginBox")
        self.setStyleSheet(
            f"""
            #loginBox {{
                border: 2px solid {theme.secondaryText};
                border-radius: 12px;
            }}
            """
        )
        loginlabel = QLabel(self.loginStatus)
        loginlabel.setWordWrap(True)
        loginlabel.setMinimumHeight(loginlabel.fontMetrics().height() * 4)

        loginButton = QPushButton("Login")
        loginButton.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        loginButton.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {theme.info};
                border: none;
                border-radius: 12px;
                padding: 4px;
            }}
            """
        )
        loginButton.clicked.connect(self.openLogin)

        # add to section layout
        sectionLayout.addWidget(loginlabel)
        sectionLayout.addWidget(loginButton)

    def openLogin(self):
        self.loginPage = LoginPage(connectionStatus=self.connectivityVM)
        self.loginPage.form.loggedIn.connect(self.onLoginStatusChanged)
        self.loginPage.show()

    def onLoginStatusChanged(self, isLoggedIn: bool):
        self.setVisible(not isLoggedIn)
        self.sessionSelector.onLoggedIn(isLoggedIn)


def _main():
    app = QApplication(sys.argv)

    # ? Feel free to change this as you need :D
    # ? I just set it as Dylan's name since he has talked about working on the project in the future
    app.setOrganizationName("DylanLammert")
    app.setApplicationName("F1DataAnalysis")

    # TODO: work on loading correct font
    # Theme.loadFonts()
    # app.setFont(Theme.fontStyles.qfont())
    database_was_missing = not Path(DB_PATH).exists()
    if database_was_missing:
        create_schema()

    window = MainWindow()
    window.showMaximized()

    if database_was_missing:
        QTimer.singleShot(0, window.bootstrapInitialRace)

    if not QSettings().value("tutorial/completed", False, type=bool):
        QTimer.singleShot(400, window.startTutorial)
    
    sys.exit(app.exec())


if __name__ == "__main__":
    _main()
