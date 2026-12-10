"""Publish four passive outputs from a single ZLinky-only runtime."""
from datetime import timedelta
from time import monotonic, time

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import (
    EVENT_STATE_REPORTED, PERCENTAGE, STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy, UnitOfPower,
)
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import (
    async_track_device_registry_updated_event,
    async_track_entity_registry_updated_event,
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_time_interval,
)

from . import DOMAIN
from .acquisition import east_value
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

    def lost(state):
        return state is None or state.attributes.get("restored") or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)

    def value_of(source, state):
        return east_value(source, state.state, state.attributes.get("unit_of_measurement"))

    def reconcile_sources(now):
        # A snapshot can veto continuity but cannot seed it. In particular,
        # an already unavailable MQTT entity may never write another state.
        if not still_bound():
            runtime.engine.invalidate(now, "source_binding_changed")
        else:
            for entity_id, source in sources.items():
                state = hass.states.get(entity_id)
                if lost(state) or value_of(source, state) is None:
                    runtime.engine.report(now, source, None)
        runtime.publish()

    @callback
    def on_report(event):
        if runtime.stopping or runtime.retired:
            return
        now = monotonic()
        state = event.data["new_state"]
        source = sources[event.data["entity_id"]]
        if not still_bound():
            runtime.engine.invalidate(now, "source_binding_changed")
        elif lost(state):
            runtime.engine.report(now, source, None)
        elif not runtime.active:
            # Remember interruptions while a checkpoint/unload is pending,
            # but never acquire positive evidence in a frozen session.
            if value_of(source, state) is None:
                runtime.engine.report(now, source, None)
            return
        elif not -1. <= (age := time() - event.time_fired.timestamp()) <= 2.:
            runtime.engine.advance(now)
            runtime.engine.counters[f"{source}_late_ha_event"] += 1
        else:
            old = event.data.get("old_state")
            old_value = value_of(source, old) if not lost(old) else None
            reported = event.event_type == EVENT_STATE_REPORTED
            if not reported and old_value is None and source in runtime.engine.blocked:
                # The first available number can be MQTT's last cached value
                # revealed again. Wait for a numeric change after recovery.
                runtime.engine.advance(now)
                runtime.engine.counters[f"{source}_ha_recovery_without_change"] += 1
                runtime.publish()
                return
            # Even without a session value, HA may explicitly tell us the
            # numeric value is unchanged (including attributes-only writes).
            observed_equal = reported or (old_value is not None and old_value == value_of(source, state))
            runtime.engine.report(now, source, state.state, state.attributes.get("unit_of_measurement"),
                                  received_at=now - max(0., age), observed_equal=observed_equal)
        runtime.publish()

    def changed_binding():
        if not (runtime.stopping or runtime.retired):
            runtime.engine.invalidate(monotonic(), "source_binding_changed")
            runtime.publish()

    @callback
    def entity_updated(event):
        data = event.data
        if (data["action"] != "update" or "old_entity_id" in data
                or {"device_id", "unique_id", "platform", "disabled_by"}.intersection(data["changes"])):
            changed_binding()

    @callback
    def device_updated(event):
        data = event.data
        if data["action"] != "update" or {"manufacturer", "model_id"}.intersection(data["changes"]):
            changed_binding()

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
    runtime.subscribe(entry, async_track_entity_registry_updated_event(hass, sources, entity_updated))
    runtime.subscribe(entry, async_track_device_registry_updated_event(hass, entry.data["meter_id"], device_updated))
    runtime.subscribe(entry, async_track_time_interval(hass, expire, timedelta(seconds=1)))
    runtime.reconcile_sources = reconcile_sources
    reconcile_sources(monotonic())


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
                attrs["method"] = self.runtime.engine.method
                attrs["sinsts_supported"] = self.runtime.engine.va_at is not None
            return attrs
        if self.key in {"deviation", "error"}:
            control = self.runtime.engine.control
            if control is not None:
                return {"window_s": round(control.duration_s, 3), "coverage_pct": 100}
        return None
