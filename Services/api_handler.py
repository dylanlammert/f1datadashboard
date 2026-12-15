# Imports
from __future__ import annotations
import fastf1
from Services.dbhandler import DBhandler
import pandas as pd
from fastf1.events import EventSchedule
from PySide6.QtCore import QObject, Signal, QRunnable
import sys
import subprocess



fastf1.logger.set_log_level("DEBUG")
fastf1.Cache.set_disabled()

class APIWorkerSignal(QObject):
    __finished = Signal(object)
    __failed = Signal(str)

    @property
    def finished_signal(self):
        return self.__finished

    @property
    def failed_signal(self):
        return self.__failed


# ? To run, use:
# ?         worker = GetRaceWorker(year, event_name, type)
# ?         worker.signal.finished_signal.connect(self.finished_signal.emit)
# ?         self.thread_pool.start(worker)
class GetRaceWorker(QRunnable):
    def __init__(self, year: int, event_name: str, type: str = "R"):
        super().__init__()
        self.year = year
        self.event_name = event_name
        self.type = type
        self.signal = APIWorkerSignal()

    def run(self):
        try:
            session_id = get_race(self.year, self.event_name, self.type)
            if session_id is None:
                raise RuntimeError("The race was not added to the local database.")
            self.signal.finished_signal.emit(session_id)
        except Exception as error:
            self.signal.failed_signal.emit(f"{type(error).__name__}: {error}")


class TokenCheckWorkerSignals(QObject):
    __finished = Signal(object)

    @property
    def finished_signal(self):
        return self.__finished


class TokenCheckWorker(QRunnable):
    def __init__(self):
        super().__init__()
        self.signal = TokenCheckWorkerSignals()

    def run(self):
        try:
            self.signal.finished_signal.emit(isTokenValid())
        except Exception as error:
            self.signal.finished_signal.emit(None)
            print(f"FastF1 authentication check failed: {error}", file=sys.stderr)


def get_schedule_by_year(year: int, testing: bool = False) -> EventSchedule:
    """When passed a year as an int, will return the name of the events.
    Should be called to gain a list of events in a year

    Args:
        year (int): Year to grab the event schedule for
        testing (bool): Whether to include testing races. Defaults to False.

    Returns:
        EventSchedule: The full event schedule of the year
    """
    yearlySchedule = fastf1.get_event_schedule(year, include_testing=testing)
    return yearlySchedule
    # Names will need to be pushed to frontend for selection.


def get_race(year: int, event_name: str, type: str = "R") -> int | None:
    """Will get a race from fastf1's API AND load it into the database

    Args:
        year (int): The year the event took place
        event_name (str): The name of the event
        type (str, optional): What type of race to grab. Types: 'FP1', 'FP2', 'FP3', 'Q', 'R'. Defaults to "R".
    """
    handler = DBhandler()
    new_session_id = None
    try:
        new_session_id = handler.loadSessionIntoDB(
            fastf1.get_session(year, event_name, type)
        )
        # Keep the new session most-recently-used and enforce the 10-slot cache.
        if new_session_id is not None:
            handler.markSessionUsed(new_session_id)
            handler.enforceSessionCacheLimit()
    finally:
        handler.close()

    return new_session_id


# Helper/Debug Functions
def _get_event_names(schedule: EventSchedule) -> pd.Series | None:
    """Helper function for getting a list of names. Scaffolded to help with frontend

    Args:
        schedule (EventSchedule): The yearly event schedule

    Returns:
        _type_: _description_
    """
    return schedule.get("EventName")


# NOTE: clean up function
def isTokenValid() -> bool | None:
    """True = valid token, False = needs login, None = couldn't tell."""

    try:
        result = subprocess.run(
            [sys.executable, "-m", "fastf1", "auth", "f1tv", "--status"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None

    # find the "token status: ..." line
    tokenLine = None
    for line in result.stdout.lower().splitlines():
        if line.startswith("token status:"):
            tokenLine = line.removeprefix("token status:").strip()
            break

    if tokenLine is None:
        return None  # unexpected output, don't guess

    if tokenLine.startswith("expires"):
        # belt and braces: also make sure the date isn't already in the past
        return True
    return False


def _main():
    get_race(2026, "Japanese Grand Prix", "R")
    handler = DBhandler()
    handler.previewDB()
    handler.close()
    return 0


# Obligatory
if __name__ == "__main__":
    _main()
