"""Publish four passive outputs from a single ZLinky-only runtime."""
from datetime import timedelta
from time import monotonic, time

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import (
    EVENT_STATE_REPORTED, PERCENTAGE, STATE_UNAVAILABLE, STATE_UNKNOWN, UnitOfEnergy, UnitOfPower,
)
from homeassistant.core import CoreState, callback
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

    initial_va = hass.states.get(entry.data["apparent"])
    boot_waiting_va = not runtime.reattached and hass.state in (CoreState.not_running, CoreState.starting) and (
        lost(initial_va) or value_of("apparent", initial_va) is None
    )

    def reconcile_sources(now, *, attaching=False):
        # A snapshot can veto continuity but cannot seed it. In particular,
        # an already unavailable MQTT entity may never write another state.
        nonlocal boot_waiting_va
        bound = still_bound()
        if not attaching or not bound:
            boot_waiting_va = False
        if not bound:
            runtime.engine.invalidate(now, "source_binding_changed")
        else:
            for entity_id, source in sources.items():
                state = hass.states.get(entity_id)
                if attaching and state is None:
                    # Not yet in the state machine on attachment is distinct
                    # from a known unavailable/restored/removed source.
                    runtime.engine.counters[f"{source}_ha_missing_at_attach"] += 1
                    continue
                if lost(state) or value_of(source, state) is None:
                    runtime.engine.report(now, source, None)
        runtime.publish()

    @callback
    def on_report(event):
        nonlocal boot_waiting_va
        if runtime.stopping or runtime.retired:
            return
        now = monotonic()
        state = event.data["new_state"]
        source = sources[event.data["entity_id"]]
        kind = "reported" if event.event_type == EVENT_STATE_REPORTED else "changed"
        runtime.observation.telemetry.received[f"{source}_{kind}"] += 1
        old = event.data.get("old_state")
        if not runtime.active or (source == "apparent" and
                                  (state is None or (not lost(old) and value_of(source, old) is not None))):
            boot_waiting_va = False
        if not still_bound():
            boot_waiting_va = False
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
            if source == "energy" and value_of(source, state) is None:
                # Late data still cannot enter the estimator. An observed
                # invalid EAST state does, however, disqualify an interval
                # crossing it for the independent longitudinal comparison.
                runtime.observation.reject_late_east(now)
        else:
            old_value = value_of(source, old) if not lost(old) else None
            reported = event.event_type == EVENT_STATE_REPORTED
            if source == "apparent" and boot_waiting_va and value_of(source, state) is not None:
                # Only a return to a usable HA state on native Core startup,
                # before any VA state in the session. This allows EAST to
                # start a new window, but conveys no numeric VA evidence.
                if not reported and old_value is None and source in runtime.engine.blocked:
                    if hass.states.get(event.data["entity_id"]) is not state:
                        return
                    boot_waiting_va = False
                    runtime.engine.invalidate(now, "waiting_evidence")
                    runtime.engine.blocked.discard(source)
                    runtime.engine.counters["apparent_ha_boot_return_without_proof"] += 1
                    runtime.publish()
                    return
                boot_waiting_va = False
            if not reported and old_value is None and (old is None or source in runtime.engine.blocked):
                # First appearance or return from a known failure can be a
                # cached value. It is not a new SINSTS observation nor an EAST
                # anchor. An actual interruption also retains its latch.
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

    def changed_binding(now):
        nonlocal boot_waiting_va
        boot_waiting_va = False
        if not (runtime.stopping or runtime.retired):
            runtime.engine.invalidate(now, "source_binding_changed")
            runtime.publish()

    @callback
    def entity_updated(event):
        data = event.data
        if (data["action"] != "update" or "old_entity_id" in data
                or {"device_id", "unique_id", "platform", "disabled_by"}.intersection(data["changes"])):
            changed_binding(monotonic())

    @callback
    def device_updated(event):
        data = event.data
        if data["action"] != "update" or {"manufacturer", "model_id"}.intersection(data["changes"]):
            changed_binding(monotonic())

    @callback
    def expire(_now):
        if runtime.active:
            now = monotonic()
            if still_bound():
                runtime.engine.advance(now)
                runtime.publish()
            else:
                changed_binding(now)
            runtime.checkpoint_if_due(now)

    runtime.subscribe(entry, async_track_state_change_event(hass, sources, on_report))
    runtime.subscribe(entry, async_track_state_report_event(hass, sources, on_report))
    runtime.subscribe(entry, async_track_entity_registry_updated_event(hass, sources, entity_updated))
    runtime.subscribe(entry, async_track_device_registry_updated_event(hass, entry.data["meter_id"], device_updated))
    runtime.subscribe(entry, async_track_time_interval(hass, expire, timedelta(seconds=1)))
    runtime.reconcile_sources = reconcile_sources
    reconcile_sources(monotonic(), attaching=True)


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
        if self.key in {"deviation", "error"}:
            writers, write = self.runtime.control_writers, self.async_write_ha_state
        else:
            writers = self.runtime.writers
            write = self._publish_power if self.key == "fixed" else self.async_write_ha_state
        writers.add(write)
        self.async_on_remove(lambda: writers.discard(write))

    def _publish_power(self):
        old = self.hass.states.get(self.entity_id)
        self.async_write_ha_state()
        state = self.hass.states.get(self.entity_id)
        if state is not None and (old is None or old.state != state.state or old.attributes != state.attributes):
            numeric_change = self.available and (old is None or old.state != state.state)
            self.runtime.observation.telemetry.ha_power_update(monotonic(), numeric_change)

    @property
    def available(self):
        # A control can be unknown while its longitudinal views are useful.
        # HA strips extra attributes from unavailable entities.
        return self.key != "fixed" or self.runtime.engine.watts is not None

    @property
    def native_value(self):
        if self.key == "fixed":
            return self.runtime.engine.watts
        if self.key == "energy":
            return self.runtime.committed_wh / 1000.
        control = self.runtime.observation.horizons.block
        if control is not None:
            error = control.estimated_wh - control.east_wh
            return error / 1000. if self.key == "deviation" else 100 * error / control.east_wh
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
            return self.runtime.observation.attributes
        return None
