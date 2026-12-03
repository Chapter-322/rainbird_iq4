"""Rain Bird IQ4 sensor platform."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import DOMAIN
from .device import zone_device_info, zone_name
from .coordinator import RainBirdCoordinator, RainBirdConfigCoordinator, RainBirdProgramCoordinator, PROGRAM_TYPE_WEEKLY, PROGRAM_TYPE_ODD, PROGRAM_TYPE_EVEN, PROGRAM_TYPE_CYCLIC, controller_is_off

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Rain Bird IQ4 sensors from a config entry."""
    coordinators        = hass.data[DOMAIN][entry.entry_id]
    coordinator         = coordinators["realtime"]
    config_coordinator  = coordinators["config"]
    program_coordinator = coordinators["program"]

    entities: list[SensorEntity] = []

    # Config-based sensors (5 min polling)
    entities.append(RainBirdControllerModeSensor(config_coordinator))
    entities.append(RainBirdAlarmSensor(coordinator, config_coordinator))
    entities.append(RainBirdWarningSensor(coordinator, config_coordinator))
    entities.append(RainBirdRainDelaySensor(config_coordinator))

    # Real-time sensors (30s polling)
    for station in coordinator.data.get("stations", []):
        entities.append(RainBirdStationSensor(
            coordinator, config_coordinator, program_coordinator, station,
            coordinators["controller_device_id"],
        ))

    # Program sensors (1h polling)
    for program in program_coordinator.data.get("programs", []):
        entities.append(RainBirdProgramSensor(program_coordinator, config_coordinator, program))

    async_add_entities(entities)


class RainBirdBaseSensor(CoordinatorEntity, SensorEntity):
    """Base class for Rain Bird IQ4 sensors."""

    def __init__(self, coordinator, config_coordinator: RainBirdConfigCoordinator) -> None:
        super().__init__(coordinator)
        self._config_coordinator = config_coordinator
        satellite = config_coordinator.data.get("satellite", {}) if config_coordinator.data else {}
        self._satellite_id = coordinator.satellite_id if hasattr(coordinator, 'satellite_id') else config_coordinator.satellite_id
        self._satellite_name = satellite.get("name", "Rain Bird IQ4")

    @property
    def device_info(self) -> DeviceInfo:
        satellite = self._config_coordinator.data.get("satellite", {}) if self._config_coordinator.data else {}
        return DeviceInfo(
            identifiers={(DOMAIN, str(self._satellite_id))},
            name=self._satellite_name,
            manufacturer="Rain Bird",
            model=satellite.get("model", "Rain Bird IQ4"),
            sw_version=satellite.get("version"),
        )


class RainBirdAlarmSensor(CoordinatorEntity, SensorEntity):
    """Sensor reporting number of unacknowledged alarms — real-time."""

    # has_entity_name lets Home Assistant compose the displayed name from the
    # device name plus the translated entity name, which is what the hardcoded
    # "<controller> Alarms" was doing by hand. The result reads the same.
    _attr_has_entity_name = True
    _attr_translation_key = "alarms"

    def __init__(self, coordinator: RainBirdCoordinator, config_coordinator: RainBirdConfigCoordinator) -> None:
        super().__init__(coordinator)
        self._satellite_id = coordinator.satellite_id
        self._attr_unique_id = f"{self._satellite_id}_alarms"
        self._attr_icon = "mdi:alarm-light"
        self._attr_native_unit_of_measurement = "alarms"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(identifiers={(DOMAIN, str(self._satellite_id))})

    @property
    def native_value(self) -> int:
        return self.coordinator.data.get("alerts", {}).get("alarms", 0) if self.coordinator.data else 0


class RainBirdWarningSensor(CoordinatorEntity, SensorEntity):
    """Sensor reporting number of unacknowledged warnings — real-time."""

    _attr_has_entity_name = True
    _attr_translation_key = "warnings"

    def __init__(self, coordinator: RainBirdCoordinator, config_coordinator: RainBirdConfigCoordinator) -> None:
        super().__init__(coordinator)
        self._satellite_id = coordinator.satellite_id
        self._attr_unique_id = f"{self._satellite_id}_warnings"
        self._attr_icon = "mdi:alert"
        self._attr_native_unit_of_measurement = "warnings"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(identifiers={(DOMAIN, str(self._satellite_id))})

    @property
    def native_value(self) -> int:
        return self.coordinator.data.get("alerts", {}).get("warnings", 0) if self.coordinator.data else 0


class RainBirdRainDelaySensor(CoordinatorEntity, SensorEntity):
    """Sensor reporting current rain delay in days — config polling."""

    _attr_has_entity_name = True
    _attr_translation_key = "rain_delay"

    def __init__(self, coordinator: RainBirdConfigCoordinator) -> None:
        super().__init__(coordinator)
        self._satellite_id = coordinator.satellite_id
        satellite = coordinator.data.get("satellite", {}) if coordinator.data else {}
        self._satellite_name = satellite.get("name", "Rain Bird IQ4")
        self._attr_unique_id = f"{self._satellite_id}_rain_delay_sensor"
        self._attr_icon = "mdi:weather-rainy"
        self._attr_native_unit_of_measurement = "days"

    @property
    def device_info(self) -> DeviceInfo:
        satellite = self.coordinator.data.get("satellite", {}) if self.coordinator.data else {}
        return DeviceInfo(
            identifiers={(DOMAIN, str(self._satellite_id))},
            name=satellite.get("name", "Rain Bird IQ4"),
            manufacturer="Rain Bird",
            model=satellite.get("model", "Rain Bird IQ4"),
            sw_version=satellite.get("version"),
        )

    @property
    def native_value(self) -> int:
        return self.coordinator.data.get("connection", {}).get("rainDelayDaysRemaining", 0)


class RainBirdStationSensor(SensorEntity):
    """Sensor reporting the current status of a single irrigation zone — real-time."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["idle", "running", "paused"]
    # The zone name comes from the controller, so only the states are
    # translated; translation_key is what points at them.
    _attr_has_entity_name = True
    _attr_translation_key = "station"
    # Since v1.8.0 each zone is a device of its own, named after the zone, so
    # the entity takes the device name instead of repeating it.
    _attr_name = None

    def __init__(
        self,
        coordinator: RainBirdCoordinator,
        config_coordinator: RainBirdConfigCoordinator,
        program_coordinator: RainBirdProgramCoordinator,
        station: dict,
        controller_device_id: str,
    ) -> None:
        self._coordinator = coordinator
        self._config_coordinator = config_coordinator
        self._program_coordinator = program_coordinator
        self._station_id = station["id"]
        satellite = config_coordinator.data.get("satellite", {}) if config_coordinator.data else {}
        self._satellite_id = coordinator.satellite_id
        self._satellite_name = satellite.get("name", "Rain Bird IQ4")
        self._attr_unique_id = f"{self._satellite_id}_station_{self._station_id}"
        self._attr_icon = "mdi:sprinkler"
        self._attr_device_info = zone_device_info(
            self._satellite_id, station, controller_device_id
        )
        # Keep the entity_id a new install gets on <controller>_<zone>, as it
        # was while the zone lived on the controller device. The card finds a
        # zone's controller from that prefix. Entities already registered
        # keep their entity_id regardless; the registry wins over this.
        self.entity_id = f"sensor.{slugify(f'{self._satellite_name} {zone_name(station)}')}"

    def _get_station(self) -> dict:
        if not self._coordinator.data:
            return {}
        for s in self._coordinator.data.get("stations", []):
            if s["id"] == self._station_id:
                return s
        return {}

    @property
    def native_value(self) -> str:
        station = self._get_station()
        status = station.get("status", "-")
        if status == "P":
            return "paused"
        if station.get("isRunning") or status == "R":
            return "running"
        return "idle"

    def _is_active(self) -> bool:
        """Return True if this station is assigned to at least one program."""
        if not self._program_coordinator.data:
            return True  # assume active if data not yet available
        for s in self._program_coordinator.data.get("stations", []):
            if s["id"] == self._station_id and s.get("programs"):
                return True
        return False

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        station = self._get_station()
        attributes = {
            "terminal":           station.get("terminal"),
            "remaining":          station.get("remaining"),
            "last_run":           station.get("lastRun"),
            "last_run_completed": station.get("lastRunCompleted"),
            "is_active":          self._is_active(),
        }
        if "runEndsAt" in station:
            attributes["run_ends_at"] = self._run_ends_at(station)
        return attributes

    @staticmethod
    def _run_ends_at(station: dict) -> datetime | None:
        """When the current run is due to finish, or None if not running.

        Comes from the controller itself (AppSync), so it holds up between
        polls and survives a restart of Home Assistant. Only MQTT-based
        controllers report it; the rest keep `remaining` alone.
        """
        ends_at = station.get("runEndsAt")
        if not ends_at:
            return None
        try:
            return datetime.fromtimestamp(ends_at, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator updates."""
        self.async_on_remove(
            self._coordinator.async_add_listener(self.async_write_ha_state)
        )
        self.async_on_remove(
            self._config_coordinator.async_add_listener(self.async_write_ha_state)
        )
        self.async_on_remove(
            self._program_coordinator.async_add_listener(self.async_write_ha_state)
        )

    @property
    def available(self) -> bool:
        return self._coordinator.last_update_success


class RainBirdProgramSensor(SensorEntity):
    """Sensor reporting the configuration of an irrigation program — program polling."""

    # etAdjustType as the Rain Bird app shows it; set_weather_adjust_manual
    # and set_weather_adjust_automatic write these same values.
    WEATHER_ADJUST = {6: "manual", 7: "automatic"}

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["scheduled", "not_scheduled", "disabled", "controller_off"]
    _attr_has_entity_name = True
    _attr_translation_key = "program_status"

    def __init__(
        self,
        coordinator: RainBirdProgramCoordinator,
        config_coordinator: RainBirdConfigCoordinator,
        program: dict,
    ) -> None:
        self._coordinator = coordinator
        self._config_coordinator = config_coordinator
        self._program_id = program["id"]
        satellite = config_coordinator.data.get("satellite", {}) if config_coordinator.data else {}
        self._satellite_id = coordinator.satellite_id
        self._satellite_name = satellite.get("name", "Rain Bird IQ4")
        self._attr_unique_id = f"{self._satellite_id}_program_{self._program_id}"
        self._attr_translation_placeholders = {"program": program["shortName"]}
        self._attr_icon = "mdi:calendar-clock"

    @property
    def device_info(self) -> DeviceInfo:
        satellite = self._config_coordinator.data.get("satellite", {}) if self._config_coordinator.data else {}
        return DeviceInfo(
            identifiers={(DOMAIN, str(self._satellite_id))},
            name=self._satellite_name,
            manufacturer="Rain Bird",
            model=satellite.get("model", "Rain Bird IQ4"),
            sw_version=satellite.get("version"),
        )

    def _get_program(self) -> dict:
        if not self._coordinator.data:
            return {}
        for p in self._coordinator.data.get("programs", []):
            if p["id"] == self._program_id:
                return p
        return {}

    @property
    def native_value(self) -> str:
        """Program status.

        Order matters: a disabled program, or one with no schedule, has
        nothing for the controller dial to suspend, so those two states win
        over controller_off and do not flip when the dial moves.
        """
        program = self._get_program()
        if not program.get("isEnabled"):
            return "disabled"
        if not program.get("startTime"):
            return "not_scheduled"
        program_type = program.get("programType", PROGRAM_TYPE_WEEKLY)
        if program_type == PROGRAM_TYPE_WEEKLY and not program.get("weekDays"):
            return "not_scheduled"
        if controller_is_off(self._config_coordinator):
            return "controller_off"
        return "scheduled"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        program = self._get_program()
        program_type = program.get("programType", PROGRAM_TYPE_WEEKLY)

        # Build schedule_type string
        if program_type == PROGRAM_TYPE_CYCLIC:
            schedule_type = f"every {program.get('skipDays', 1)} days"
        elif program_type == PROGRAM_TYPE_ODD:
            schedule_type = "odd days"
        elif program_type == PROGRAM_TYPE_EVEN:
            schedule_type = "even days"
        else:
            schedule_type = "weekly"

        attrs = {
            "start_time":      program.get("startTime"),
            "schedule_type":   schedule_type,
            "steps":           program.get("steps"),
            # No default for a missing etAdjustType: it must read "unknown",
            # not pass for manual.
            "weather_adjust":  self.WEATHER_ADJUST.get(program.get("etAdjustType"), "unknown"),
            "seasonal_adjust": program.get("adjustedValue"),
            # Values as Rain Bird reports them. schedule_type falls back to
            # "weekly" and weather_adjust to "unknown" for anything
            # unrecognised, so these are what tells an unmapped value apart.
            # raw_program_type still reads 0 (weekly) when Rain Bird omits
            # the type, because the coordinator defaults it.
            "raw_program_type":   program.get("programType"),
            "raw_et_adjust_type": program.get("etAdjustType"),
        }

        # next_run is calculated for all program types in the coordinator.
        # With the controller on OFF there is no next run: the schedule stays
        # configured (and in the attributes above) but will not fire.
        next_run = program.get("nextRun")
        if next_run and not controller_is_off(self._config_coordinator):
            attrs["next_run"] = next_run

        if program_type == PROGRAM_TYPE_WEEKLY:
            attrs["week_days"] = program.get("weekDays", [])
        elif program_type in (PROGRAM_TYPE_ODD, PROGRAM_TYPE_EVEN):
            excluded = program.get("excludedWeekDays", [])
            if excluded:
                attrs["excluded_days"] = excluded
        elif program_type == PROGRAM_TYPE_CYCLIC:
            attrs["skip_days"] = program.get("skipDays", 1)
            excluded = program.get("excludedWeekDays", [])
            if excluded:
                attrs["excluded_days"] = excluded

        return attrs

    async def async_added_to_hass(self) -> None:
        """Subscribe to coordinator updates."""
        self.async_on_remove(
            self._coordinator.async_add_listener(self.async_write_ha_state)
        )
        self.async_on_remove(
            self._config_coordinator.async_add_listener(self.async_write_ha_state)
        )

    @property
    def available(self) -> bool:
        return self._coordinator.last_update_success


class RainBirdControllerModeSensor(CoordinatorEntity, SensorEntity):
    """Sensor reporting the controller operating mode — config polling."""

    MODES = {1: "off", 2: "auto"}

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["off", "auto"]
    _attr_has_entity_name = True
    _attr_translation_key = "controller_mode"

    def __init__(self, coordinator: RainBirdConfigCoordinator) -> None:
        super().__init__(coordinator)
        self._satellite_id = coordinator.satellite_id
        satellite = coordinator.data.get("satellite", {}) if coordinator.data else {}
        self._satellite_name = satellite.get("name", "Rain Bird IQ4")
        self._attr_unique_id = f"{self._satellite_id}_controller_mode"
        self._attr_icon = "mdi:controller"

    @property
    def device_info(self) -> DeviceInfo:
        satellite = self.coordinator.data.get("satellite", {}) if self.coordinator.data else {}
        return DeviceInfo(
            identifiers={(DOMAIN, str(self._satellite_id))},
            name=self._satellite_name,
            manufacturer="Rain Bird",
            model=satellite.get("model", "Rain Bird IQ4"),
            sw_version=satellite.get("version"),
        )

    @property
    def native_value(self) -> str | None:
        """Operating mode, or None for a value outside MODES.

        An enum sensor may only report one of its declared options, so an
        unrecognised mode returns None and Home Assistant shows it as unknown,
        exactly as the literal "unknown" string did before.
        """
        mode = self.coordinator.data.get("satellite", {}).get("systemMode") if self.coordinator.data else None
        return self.MODES.get(mode)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The mode exactly as Rain Bird reports it, and where it came from.

        Only "off" and "auto" are mapped so far; a controller in any other
        mode reads as unknown. The raw value is what a user can report so the
        missing mode can be mapped. mode_source is "satellite" (GetSatellite)
        or "fallback" (GetSatelliteList, used when GetSatellite is refused);
        a fallback OFF does not suspend program schedules, and this attribute
        is how a user can tell why.
        """
        satellite = self.coordinator.data.get("satellite", {}) if self.coordinator.data else {}
        return {
            "raw_mode": satellite.get("systemMode"),
            "mode_source": satellite.get("modeSource"),
        }
