"""Publish four passive outputs from a single ZLinky-only runtime."""
from datetime import timedelta
from time import monotonic, time

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfPower
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_time_interval,
)

from . import DOMAIN
from .sources import source_device

SPECS = {
    "fixed": ("power", UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
    "energy": ("energy", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY,
               SensorStateClass.TOTAL_INCREASING),
    "deviation": ("deviation", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, None),
    "error": ("error", PERCENTAGE, None, None),
}


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = entry.runtime_data
    sources = {entry.data[key]: key for key in ("energy", "apparent")}
    async_add_entities([FusionSensor(entry, runtime, key) for key in SPECS])

    def still_bound():
        return source_device(hass, entry.data["energy"], entry.data["apparent"]) == entry.data["meter_id"]

    @callback
    def on_report(event):
        if not runtime.active:
            return
        now = monotonic()
        state = event.data["new_state"]
        age = time() - event.time_fired.timestamp()
        source = sources[event.data["entity_id"]]
        if (state is None or state.attributes.get("restored") or not -1. <= age <= 2. or not still_bound()):
            runtime.engine.report(now, source, None)
        else:
            runtime.engine.report(now, source, state.state, state.attributes.get("unit_of_measurement"))
        runtime.publish()

    @callback
    def expire(_now):
        if runtime.active:
            now = monotonic()
            if still_bound():
                runtime.engine.advance(now)
            else:
                runtime.engine.invalidate(now, "source_binding_changed")
            runtime.publish()
            runtime.checkpoint_if_due(now)

    runtime.subscribe(entry, async_track_state_change_event(hass, sources, on_report))
    runtime.subscribe(entry, async_track_state_report_event(hass, sources, on_report))
    runtime.subscribe(entry, async_track_time_interval(hass, expire, timedelta(seconds=1)))


class FusionSensor(SensorEntity):
    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, entry, runtime, key):
        self.runtime, self.key = runtime, key
        (self._attr_translation_key, self._attr_native_unit_of_measurement,
         self._attr_device_class, self._attr_state_class) = SPECS[key]
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name=entry.title,
                                            manufacturer="PowerFusion", model="ZLinky TIC")
        self._attr_suggested_display_precision = {"fixed": 0, "energy": 4, "deviation": 4, "error": 2}[key]

    async def async_added_to_hass(self):
        write = self.async_write_ha_state
        self.runtime.writers.add(write)
        self.async_on_remove(lambda: self.runtime.writers.discard(write))

    @property
    def available(self):
        return (self.key == "energy" or (self.runtime.engine.watts is not None if self.key == "fixed"
                                        else self.runtime.engine.control is not None))

    @property
    def native_value(self):
        if self.key == "fixed":
            return self.runtime.engine.watts
        if self.key == "energy":
            return self.runtime.committed_wh / 1000.
        control = self.runtime.engine.control
        if control is not None:
            return control.error_wh / 1000. if self.key == "deviation" else control.error_pct
        return None

    @property
    def extra_state_attributes(self):
        if self.key == "fixed":
            attrs = {"estimated": True}
            if self.runtime.valid_until is not None:
                attrs["valid_until"] = self.runtime.valid_until
            return attrs
        if self.key in {"deviation", "error"}:
            control = self.runtime.engine.control
            if control is not None:
                return {"window_s": round(control.duration_s, 3), "coverage_pct": 100}
        return None
