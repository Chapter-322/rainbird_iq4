"""Program sensor and calendar: weather_adjust labels and controller OFF.

Background:
- etAdjustType 6 is manual seasonal adjust and 7 is automatic, as the Rain
  Bird app shows them and as set_weather_adjust_manual / _automatic write
  them. Type 6 used to read "none", which was false for a program watering
  at a manual percentage (issue #23).
- With the controller dial on OFF (systemMode 1) Rain Bird suspends every
  schedule, yet programs read "scheduled" with a next_run and the calendar
  listed runs that would never happen. The app still offers manual runs.
  Only an OFF read from GetSatellite counts: the GetSatelliteList fallback
  can read OFF on ME3 accounts whose schedule is running.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from homeassistant.util import dt as dt_util

from custom_components.rainbird_iq4.calendar import RainBirdCalendar
from custom_components.rainbird_iq4.coordinator import (
    PROGRAM_TYPE_WEEKLY,
    RainBirdConfigCoordinator,
    RainBirdProgramCoordinator,
)
from custom_components.rainbird_iq4.sensor import (
    RainBirdControllerModeSensor,
    RainBirdProgramSensor,
)

MODE_OFF = 1
MODE_AUTO = 2
# Literals, not the module constants: they are the public values of the
# mode_source attribute, and the suite must also import against v1.10.2.
MODE_SOURCE_SATELLITE = "satellite"
MODE_SOURCE_FALLBACK = "fallback"


class FakeCoordinator:
    """Just what the program sensor and the calendar read from a coordinator."""

    def __init__(self, data) -> None:
        self.data = data
        self.satellite_id = 1
        self.last_update_success = True
        self.listeners: list = []

    def async_add_listener(self, update_callback, context=None):
        self.listeners.append(update_callback)
        return lambda: self.listeners.remove(update_callback)

    def push(self, data) -> None:
        """What a poll does: new data, then every listener is called."""
        self.data = data
        for listener in list(self.listeners):
            listener()


def program(**overrides) -> dict:
    """A program as RainBirdProgramCoordinator stores it."""
    base = {
        "id": 100,
        "name": "Program A",
        "shortName": "A",
        "isEnabled": True,
        "startTime": "05:00",
        "programType": PROGRAM_TYPE_WEEKLY,
        "weekDays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "excludedWeekDays": [],
        "skipDays": 1,
        "nextCyclicalStartDate": None,
        "nextRun": "2026-12-05",
        "adjust": 100,
        "adjustedValue": 100,
        "steps": 2,
        "etAdjustType": 6,
    }
    base.update(overrides)
    return base


def program_data(prog: dict) -> dict:
    return {"programs": [prog], "stations": []}


def config_data(mode, source=MODE_SOURCE_SATELLITE) -> dict:
    return {"satellite": {"name": "ESP-TM2", "systemMode": mode, "modeSource": source}}


def make_sensor(prog: dict, mode=MODE_AUTO, config=None):
    programs = FakeCoordinator(program_data(prog))
    config = config or FakeCoordinator(config_data(mode))
    return RainBirdProgramSensor(programs, config, prog), programs, config


def make_calendar(prog: dict, mode=MODE_AUTO, source=MODE_SOURCE_SATELLITE):
    programs = FakeCoordinator(program_data(prog))
    config = FakeCoordinator(config_data(mode, source))
    tz = dt_util.get_default_time_zone()
    return RainBirdCalendar(programs, config, prog, tz), programs, config


# --- weather_adjust ---------------------------------------------------------

@pytest.mark.parametrize(
    ("et_type", "label"),
    [(6, "manual"), (7, "automatic"), (5, "unknown"), (None, "unknown")],
)
def test_weather_adjust_label(et_type, label):
    sensor, _, _ = make_sensor(program(etAdjustType=et_type))
    attrs = sensor.extra_state_attributes
    assert attrs["weather_adjust"] == label
    # The raw value is passed through untouched, absent included.
    assert attrs["raw_et_adjust_type"] == et_type


def test_weather_adjust_absent_key_is_unknown():
    prog = program()
    del prog["etAdjustType"]
    sensor, _, _ = make_sensor(prog)
    attrs = sensor.extra_state_attributes
    assert attrs["weather_adjust"] == "unknown"
    assert attrs["raw_et_adjust_type"] is None


def _api_program(**overrides) -> dict:
    """A program as GetProgramList returns it."""
    base = {
        "id": 100,
        "name": "Program A",
        "shortName": "A",
        "isEnabled": True,
        "startTime": "2026-01-01T05:00:00",
        "type": PROGRAM_TYPE_WEEKLY,
        "weekDays": "0101010",
        "hybridWeekDays": "",
        "skipDays": 1,
        "programAdjust": 20,
        "tempProgramAdjust": 80,
        "numberOfProgramSteps": 2,
        "etAdjustType": 6,
    }
    base.update(overrides)
    return base


def _fetch_programs(hass, api_program: dict) -> dict:
    api = MagicMock()
    api.get_program_list.return_value = [api_program]
    api.get_station_list.return_value = []
    api.get_programs_assigned_runtime.return_value = []
    api.get_flow_elements.return_value = []
    api.get_flow_monitoring.return_value = {}
    coordinator = RainBirdProgramCoordinator(hass, api, 1, 3600)
    return coordinator._fetch_data()["programs"][0]


async def test_coordinator_keeps_absent_et_adjust_type_absent(hass):
    """An absent etAdjustType must not be stored as 6: that would report the
    program as manual and hide the gap from raw_et_adjust_type."""
    api_program = _api_program()
    del api_program["etAdjustType"]
    stored = _fetch_programs(hass, api_program)
    assert stored["etAdjustType"] is None
    # The manual percentage is still the best reading of an untyped program.
    assert stored["adjustedValue"] == 20


@pytest.mark.parametrize(("et_type", "value"), [(6, 20), (7, 80)])
async def test_coordinator_adjusted_value_follows_type(hass, et_type, value):
    stored = _fetch_programs(hass, _api_program(etAdjustType=et_type))
    assert stored["etAdjustType"] == et_type
    assert stored["adjustedValue"] == value


# --- program status ---------------------------------------------------------

def test_scheduled_in_auto():
    sensor, _, _ = make_sensor(program(), MODE_AUTO)
    assert sensor.native_value == "scheduled"
    assert sensor.extra_state_attributes["next_run"] == "2026-12-05"


def test_controller_off_suspends_the_schedule():
    sensor, _, _ = make_sensor(program(), MODE_OFF)
    assert sensor.native_value == "controller_off"
    assert "controller_off" in sensor.options
    attrs = sensor.extra_state_attributes
    assert "next_run" not in attrs
    # The schedule itself is still configured and still shown.
    assert attrs["start_time"] == "05:00"
    assert attrs["week_days"] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert attrs["steps"] == 2


def test_disabled_wins_over_controller_off():
    sensor, _, _ = make_sensor(program(isEnabled=False), MODE_OFF)
    assert sensor.native_value == "disabled"


def test_not_scheduled_wins_over_controller_off():
    """Nothing to suspend: the state must not flip with the dial."""
    sensor, _, _ = make_sensor(program(startTime=None), MODE_OFF)
    assert sensor.native_value == "not_scheduled"
    sensor, _, _ = make_sensor(program(weekDays=[]), MODE_OFF)
    assert sensor.native_value == "not_scheduled"


@pytest.mark.parametrize("mode", [None, 0, 3, "1"])
def test_unknown_mode_does_not_hide_the_schedule(mode):
    sensor, _, _ = make_sensor(program(), mode)
    assert sensor.native_value == "scheduled"
    assert sensor.extra_state_attributes["next_run"] == "2026-12-05"


@pytest.mark.parametrize("source", [MODE_SOURCE_FALLBACK, None])
def test_off_from_an_untrusted_source_does_not_hide_the_schedule(source):
    """On some ME3 accounts the GetSatelliteList fallback reads OFF while the
    schedule runs; only GetSatellite's OFF suspends it."""
    config = FakeCoordinator(config_data(MODE_OFF, source))
    sensor, _, _ = make_sensor(program(), config=config)
    assert sensor.native_value == "scheduled"
    assert sensor.extra_state_attributes["next_run"] == "2026-12-05"


async def test_calendar_keeps_runs_for_a_fallback_off(hass):
    calendar, _, _ = make_calendar(program(), MODE_OFF, MODE_SOURCE_FALLBACK)
    start = dt_util.now()
    assert await calendar.async_get_events(hass, start, start + timedelta(days=7))
    assert calendar.event is not None


def _fetch_config(hass, satellite: dict | None, satellite_list: list) -> dict:
    api = MagicMock()
    api.get_satellite.return_value = satellite
    api.get_satellite_list.return_value = satellite_list
    api.get_sensor_list.return_value = []
    coordinator = RainBirdConfigCoordinator(hass, api, 1, 300)
    return coordinator._fetch_data()


async def test_config_records_mode_from_get_satellite(hass):
    data = _fetch_config(hass, {"id": 1, "logicalDialPos": MODE_OFF}, [])
    assert data["satellite"]["systemMode"] == MODE_OFF
    assert data["satellite"]["modeSource"] == MODE_SOURCE_SATELLITE


async def test_config_records_mode_from_the_fallback(hass):
    data = _fetch_config(hass, None, [{"id": 1, "frontPanelState": MODE_OFF}])
    assert data["satellite"]["systemMode"] == MODE_OFF
    assert data["satellite"]["modeSource"] == MODE_SOURCE_FALLBACK
    # ...and that OFF does not suspend the schedule.
    sensor, _, _ = make_sensor(program(), config=FakeCoordinator(data))
    assert sensor.native_value == "scheduled"


@pytest.mark.parametrize("source", [MODE_SOURCE_SATELLITE, MODE_SOURCE_FALLBACK])
def test_controller_mode_sensor_publishes_mode_source(source):
    sensor = RainBirdControllerModeSensor(FakeCoordinator(config_data(MODE_OFF, source)))
    assert sensor.native_value == "off"
    assert sensor.extra_state_attributes == {"raw_mode": MODE_OFF, "mode_source": source}


def test_no_config_data_does_not_hide_the_schedule():
    sensor, _, _ = make_sensor(program(), config=FakeCoordinator(None))
    assert sensor.native_value == "scheduled"


async def test_mode_change_reaches_the_sensor_without_reload():
    sensor, _, config = make_sensor(program(), MODE_AUTO)
    sensor.async_write_ha_state = MagicMock()
    await sensor.async_added_to_hass()
    config.push(config_data(MODE_OFF))
    sensor.async_write_ha_state.assert_called()
    assert sensor.native_value == "controller_off"
    config.push(config_data(MODE_AUTO))
    assert sensor.native_value == "scheduled"


# --- calendar ---------------------------------------------------------------

async def test_calendar_lists_runs_in_auto(hass):
    calendar, _, _ = make_calendar(program(), MODE_AUTO)
    start = dt_util.now()
    events = await calendar.async_get_events(hass, start, start + timedelta(days=7))
    assert events
    assert calendar.event is not None


async def test_calendar_is_empty_with_controller_off(hass):
    calendar, _, _ = make_calendar(program(), MODE_OFF)
    start = dt_util.now()
    assert await calendar.async_get_events(hass, start, start + timedelta(days=7)) == []
    assert calendar.event is None


@pytest.mark.parametrize("mode", [None, 0, 3])
async def test_calendar_keeps_runs_for_unknown_mode(hass, mode):
    calendar, _, _ = make_calendar(program(), mode)
    start = dt_util.now()
    assert await calendar.async_get_events(hass, start, start + timedelta(days=7))


async def test_mode_change_reaches_the_calendar_without_reload(hass):
    calendar, _, config = make_calendar(program(), MODE_AUTO)
    calendar.async_write_ha_state = MagicMock()
    await calendar.async_added_to_hass()
    assert calendar.event is not None
    config.push(config_data(MODE_OFF))
    calendar.async_write_ha_state.assert_called()
    assert calendar.event is None
    config.push(config_data(MODE_AUTO))
    assert calendar.event is not None


# --- manual control is untouched by OFF ---------------------------------------

def test_manual_control_does_not_read_the_controller_mode():
    """The Rain Bird app keeps offering manual runs in OFF, so the switches
    and Run Program buttons must not depend on the controller mode, read
    directly or through the schedule gate."""
    from pathlib import Path

    base = Path(__file__).parent.parent / "custom_components" / "rainbird_iq4"
    for name in ("switch.py", "button.py"):
        source = (base / name).read_text()
        for marker in ("systemMode", "modeSource", "controller_is_off", "SYSTEM_MODE_OFF"):
            assert marker not in source, (name, marker)


async def test_stale_off_does_not_hide_the_schedule(hass):
    """Once config polling has failed, the last known OFF is not trusted:
    the dial may have gone back to AUTO meanwhile."""
    config = FakeCoordinator(config_data(MODE_OFF))
    config.last_update_success = False
    sensor, _, _ = make_sensor(program(), config=config)
    assert sensor.native_value == "scheduled"
    assert sensor.extra_state_attributes["next_run"] == "2026-12-05"
    calendar = RainBirdCalendar(
        FakeCoordinator(program_data(program())), config, program(),
        dt_util.get_default_time_zone(),
    )
    assert calendar.event is not None
