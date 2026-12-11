"""Fixture only: inspect actual Core listener and timer registrations."""
from threading import Event
from time import monotonic, time
from unittest.mock import patch

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.tasks import StatisticsTask
from homeassistant.core import SupportsResponse
from homeassistant.helpers.event import _TRACK_STATE_CHANGE_DATA, _TRACK_STATE_REPORT_DATA
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt


async def async_setup(hass, config):
    checkpoints = {}
    failed_unloads = {}
    async def registrations(_call):
        counts = {}
        for label, key in (('changes', _TRACK_STATE_CHANGE_DATA),
                           ('reports', _TRACK_STATE_REPORT_DATA)):
            tracker = hass.data.get(key)
            counts[label] = sum(
                job.target.__module__ == 'custom_components.powerfusion.sensor'
                for jobs in tracker.callbacks.values() for job in jobs
            ) if tracker else 0
        counts['timers'] = 0
        for handle in hass.loop._scheduled:
            if not handle.cancelled():
                tracker = getattr(handle._callback, '__self__', None)
                action = getattr(tracker, 'action', None)
                if (getattr(action, '__module__', None) == 'custom_components.powerfusion.sensor'
                        and action.__name__ == 'expire'):
                    counts['timers'] += 1
        return counts

    async def compile_stats(_call):
        recorder = get_instance(hass)
        now = dt.utcnow()
        start = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0)
        recorder.queue_task(StatisticsTask(start, False))
        await recorder.async_block_till_done()
        return {}

    async def report_times(_call):
        return {state.entity_id: state.last_reported.isoformat()
                for state in hass.states.async_all('sensor') if state.entity_id.startswith('sensor.pf_lab_')}

    async def shorten_control(call):
        entry = hass.config_entries.async_get_entry(call.data['entry_id'])
        entry.runtime_data.engine.control_horizon = 10.
        return {}

    async def rebind_fixture_sources(call):
        entry = hass.config_entries.async_get_entry(call.data['entry_id'])
        other = hass.config_entries.async_get_entry(call.data['target_entry_id'])
        for key in ('energy', 'apparent'):
            er.async_get(hass).async_update_entity(entry.data[key], device_id=other.data['meter_id'])
        return {}

    async def block_checkpoint(call):
        from custom_components.powerfusion import runtime as component
        entry = hass.config_entries.async_get_entry(call.data['entry_id'])
        runtime = entry.runtime_data
        started = checkpoints[entry.entry_id] = Event()
        write = component.write_total

        def delayed(path, amount, *extra):
            if path == runtime.path:
                started.set()
                Event().wait(45)
            return write(path, amount, *extra)

        component.write_total = delayed
        runtime.next_checkpoint = monotonic()
        return {}

    async def checkpoint_started(call):
        return {'started': checkpoints[call.data['entry_id']].is_set()}

    async def shift_projection(call):
        from custom_components.powerfusion import runtime as component
        seconds = call.data["seconds"]
        component.time = lambda: time() + seconds
        return {}

    async def shift_control_clock(call):
        runtime = hass.config_entries.async_get_entry(call.data["entry_id"]).runtime_data
        seconds = call.data["seconds"]
        runtime.observation.clock = lambda: time() + seconds
        return {}

    async def shift_receipt_gate(call):
        from custom_components.powerfusion import sensor as component
        seconds = call.data["seconds"]
        component.time = lambda: time() + seconds
        return {}

    async def reference_probe(call):
        runtime = hass.config_entries.async_get_entry(call.data["entry_id"]).runtime_data
        observation = runtime.observation
        span = observation.horizons.lifetime
        return {"anchored": observation.east_anchor is not None, "continuous": span.continuous,
                "reference_s": span.reference_s}

    async def bounce_binding(call):
        entry = hass.config_entries.async_get_entry(call.data["entry_id"])
        other = hass.config_entries.async_get_entry(call.data["target_entry_id"])
        registry = er.async_get(hass)
        registry.async_update_entity(entry.data["apparent"], device_id=other.data["meter_id"])
        registry.async_update_entity(entry.data["apparent"], device_id=entry.data["meter_id"])
        return {}

    async def begin_failed_unload(call):
        from custom_components import powerfusion
        from custom_components.powerfusion import runtime as component
        entry = hass.config_entries.async_get_entry(call.data["entry_id"])
        runtime = entry.runtime_data
        started, release = Event(), Event()
        write = component.write_total

        def held_failure(path, amount, *extra):
            if path != runtime.path:
                return write(path, amount, *extra)
            started.set()
            release.wait(25)
            raise OSError("fixture: failed final checkpoint")

        async def run():
            with patch.object(component, "write_total", held_failure), patch.object(component, "_LOGGER"):
                return await powerfusion.async_unload_entry(hass, entry)

        task = hass.async_create_task(run())
        failed_unloads[entry.entry_id] = release, task
        return {"started": await hass.async_add_executor_job(started.wait, 8)}

    async def finish_failed_unload(call):
        release, task = failed_unloads.pop(call.data["entry_id"])
        release.set()
        return {"unloaded": await task}

    async def source_latches(call):
        entry = hass.config_entries.async_get_entry(call.data["entry_id"])
        return {"blocked": sorted(entry.runtime_data.engine.blocked)}

    for service, action in (('registrations', registrations), ('compile_stats', compile_stats),
                            ('report_times', report_times), ('shorten_control', shorten_control),
                            ('rebind_fixture_sources', rebind_fixture_sources), ('block_checkpoint', block_checkpoint),
                            ('checkpoint_started', checkpoint_started), ('shift_projection', shift_projection),
                            ('shift_control_clock', shift_control_clock), ('shift_receipt_gate', shift_receipt_gate),
                            ('reference_probe', reference_probe),
                            ('bounce_binding', bounce_binding), ('source_latches', source_latches),
                            ('begin_failed_unload', begin_failed_unload), ('finish_failed_unload', finish_failed_unload)):
        hass.services.async_register('pf_qualification', service, action,
                                     supports_response=SupportsResponse.ONLY)
    return True
