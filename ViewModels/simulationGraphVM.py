# needed view models import
# from ViewModels.raceSimulationVM import PlayControlsVM
# from ViewModels.trackStatusVM import TrackStatusVM

# import things needed for graphs
import sqlite3

import numpy as np
from matplotlib import colormaps

# from UI.Theme import theme
import pandas as pd
from UI.Theme import theme
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from PySide6.QtCore import Signal
from ViewModels.sessionSelectorVM import SessionSelectorVM
from Services.dbhandler import DBhandler
from ViewModels.driverStandingsVM import FocusDriverVM
from ViewModels.raceSimulationVM import PlayControlsVM

""" 
    TODO:
        - make the canvas draw based on current theme
        - make the draw go based off of db
"""


class SimulationCanvas(FigureCanvasQTAgg):
    predictionStatusChanged = Signal(str)
    predictedPositionsChanged = Signal(dict)

    def __init__(
        self,
        sessionSelectorVM: SessionSelectorVM,
        raceDataVM: FocusDriverVM,
        playControlsVM: PlayControlsVM,
    ):
        # initialize the figure to place the simulated race
        self.figure = Figure(facecolor=theme.background)
        self.ax = self.figure.add_axes([0, 0, 1, 1])
        self.drivers: list
        self.raceDataVM = raceDataVM
        self.playControlsVM = playControlsVM
        # share memory location of the sessionSelectorVM
        self.sessionSelectorVM = sessionSelectorVM
        super().__init__(self.figure)
        # might remove this and just not add the axes in the previous init
        self.dbHandler = DBhandler()
        self.ax.set_axis_off()
        self.ax.set_aspect("equal", adjustable="datalim")
        self.ax.set_facecolor("none")
        # driver_code, {x,y datat}
        self.driverGPSPos: dict[str, pd.DataFrame] = {}
        self.driverArtists: dict[str, tuple] = {}
        self.driverColors: dict[str, str | tuple[float, ...]] = {}
        self.teamColors: dict[str, str | None] = {}
        self.predictedPositions: dict[str, int] = {}
        self.predictionStatus = "Waiting for race..."
        self.trackAngle = 0.0
        """
        for spine in self.ax.spines.values():
            spine.set_visible(False)
        """
        self.ax.margins(0.03)
        self.sessionSelectorVM.currentSessionIDChanged.connect(self.drawTrackOutline)
        self.playControlsVM.updatedTime.connect(self.drawDriversAtTime)
        # self.loadDriverGPSPos()
        # print(f" VER gps pos data frame \n {self.getDriverGPSPos(abbr = "VER")}")

    def onSessionChanged(self, session_id: int):
        """_when session is changed load drivers GPS data into mem and draw the track outline for the race_"""
        self.loadDriverGPSPos(session_id=session_id)

    def getDriverGPSPos(self, abbr: str) -> pd.DataFrame | None:
        """_test to insure driver data was loaded into driverGPSPos dict_

        Args:
            abbr (str): _driver code to fetch by _

        Returns:
            pd.DataFrame | None: _convert the data into a dataframe_
        """
        return self.driverGPSPos.get(abbr.upper()).head(5)

    # TODO: refactor to pull the data from the db
    def loadDriverGPSPos(self, session_id: int):
        """__

        Args:
            session_id (int): _description_
        """

        session: pd.DataFrame
        # session = fastf1.get_session(year, event, sessionType)
        # session.load(telemetry=True, laps=True, weather=False, messages=False)
        session = self.dbHandler.getDataFromTable()
        for driverNumber in session.drivers:
            abbr = session.get_driver(driverNumber)["Abbreviation"]
            laps = session.laps.pick_drivers(driverNumber)

            frames = []
            for _, lap in laps.iterlaps():
                pos = lap.get_pos_data().assign(LapNumber=lap["LapNumber"])
                frames.append(pos)

            if frames:
                # one DataFrame per driver: X, Y, Z, Status, Time, SessionTime, LapNumber, ...
                self.driverGPSPos[abbr] = pd.concat(frames, ignore_index=True)

    # NOTE: refactoring to pull data from db instead
    def drawTrackOutline(self, session_id: int):
        # make this modular and don't load a fastf1 session every time pull data from rows in the database
        self.ax.clear()
        self.ax.set_aspect("equal")
        self.ax.axis("off")
        self.driverArtists.clear()
        self.driverColors.clear()
        self.teamColors = self.dbHandler.getDriverColors(session_id)
        self.predictedPositions.clear()
        # try to predict the final positions of the drivers
        try:
            from ML.pretrained_race import predict_pretrained_race

            predictions = predict_pretrained_race(session_id, self.dbHandler)
            self.predictedPositions = {
                str(row.driver_code).strip().upper(): int(row.predicted_position)
                for row in predictions.itertuples()
            }
            self.predictionStatus = "Predictions available"
        # when we want to test the error add to the print statement
        except (OSError, ValueError, KeyError, sqlite3.Error, ImportError) as error:
            self.predictionStatus = (
                f"Can't predict finish positions"
            )
        self.predictionStatusChanged.emit(self.predictionStatus)
        self.predictedPositionsChanged.emit(self.predictedPositions.copy())

        fastestLap: pd.DataFrame = self.dbHandler.getFastestLapPositions(session_id)
        circuitCornerInfo: pd.DataFrame = self.dbHandler.getCorners(session_id)
        circuitRotation: float = self.dbHandler.getCircuitRotation(session_id)

        if fastestLap.empty:
            print(f"drawTrackOutline: no fastestLap for session {session_id}")
            self.draw_idle()
            return

        # lap = session.laps.pick_fastest()
        # print(pos.columns)
        # circuit_info = session.get_circuit_info()
        # Get an array of shape [n, 2] where n is the number of points and the second
        # axis is x and y.
        track = fastestLap.loc[:, ["x_pos", "y_pos"]].to_numpy()

        # Convert the rotation angle from degrees to radian.
        track_angle = circuitRotation / 180 * np.pi
        self.trackAngle = track_angle

        # Rotate and plot the track map.
        rotated_track = self.rotate(track, angle=track_angle)
        self.ax.plot(rotated_track[:, 0], rotated_track[:, 1])
        offset_vector = [500, 0]  # offset length is chosen arbitrarily to 'look good'

        # Iterate over all corners.
        for _, corner in circuitCornerInfo.iterrows():
            # Create a string from corner number and letter
            txt = f"{corner['corner_number']}{corner['letter']}"

            # Convert the angle from degrees to radian.
            offset_angle = corner["angle"] / 180 * np.pi

            # Rotate the offset vector so that it points sideways from the track.
            offset_x, offset_y = self.rotate(offset_vector, angle=offset_angle)

            # Add the offset to the position of the corner
            text_x = corner["x_pos"] + offset_x
            text_y = corner["y_pos"] + offset_y

            # Rotate the text position equivalently to the rest of the track map
            text_x, text_y = self.rotate([text_x, text_y], angle=track_angle)

            # Rotate the center of the corner equivalently to the rest of the track map
            track_x, track_y = self.rotate(
                [corner["x_pos"], corner["y_pos"]], angle=track_angle
            )

            # Draw a circle next to the track.
            self.ax.scatter(text_x, text_y, color="grey", s=140)

            # Draw a line from the track to this circle.
            self.ax.plot([track_x, text_x], [track_y, text_y], color="grey")

            # Finally, print the corner number inside the circle.
            self.ax.text(
                text_x,
                text_y,
                txt,
                va="center_baseline",
                ha="center",
                size="small",
                color="white",
            )

        # run outside of the loop
        # plt.title(session.event['Location'])
        # plt.show()
        self.ax.relim()
        self.ax.autoscale_view()
        self.drawDriversAtTime(self.playControlsVM.currentTime)

    def drawDriversAtTime(self, currentTime: float):
        positions = self.raceDataVM.getDriverPositionsAtTime(currentTime)
        visibleDrivers = set()

        for driverCode, sample in positions.items():
            x, y = self.rotate(
                [sample["x_pos"], sample["y_pos"]], angle=self.trackAngle
            )
            if driverCode not in self.driverArtists:
                color = self.teamColors.get(driverCode)
                if color is None:
                    color = colormaps["tab20"](len(self.driverColors) % 20)
                self.driverColors[driverCode] = color
                marker = self.ax.scatter(
                    [x],
                    [y],
                    color=color,
                    s=24,
                    edgecolors=theme.background,
                    linewidths=0.6,
                    zorder=6,
                )
                label = self.ax.annotate(
                    driverCode,
                    (x, y),
                    xytext=(3, 3),
                    textcoords="offset points",
                    color=theme.primaryText,
                    fontsize=7,
                    fontweight="bold",
                    bbox={
                        "boxstyle": "round,pad=0.15",
                        "fc": theme.background,
                        "ec": "none",
                        "alpha": 0.8,
                    },
                    zorder=7,
                )
                self.driverArtists[driverCode] = (marker, label)

            marker, label = self.driverArtists[driverCode]
            marker.set_offsets([[x, y]])
            marker.set_visible(True)
            predictedPosition = self.predictedPositions.get(driverCode.upper())
            label.set_text(
                f"{driverCode} · P{predictedPosition}"
                if predictedPosition is not None
                else f"{driverCode} · P?"
            )
            label.xy = (x, y)
            label.set_visible(True)
            visibleDrivers.add(driverCode)

        for driverCode, (marker, label) in self.driverArtists.items():
            if driverCode not in visibleDrivers:
                marker.set_visible(False)
                label.set_visible(False)

        self.draw_idle()

    def rotate(self, xy, *, angle):
        rot_mat = np.array(
            [[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]]
        )
        return np.matmul(xy, rot_mat)


if __name__ == "__main__":
    simulation = SimulationCanvas()
