"""Fixture only: inspect actual Core listener and timer registrations."""
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.tasks import StatisticsTask
from homeassistant.core import SupportsResponse
from homeassistant.helpers.event import _TRACK_STATE_CHANGE_DATA, _TRACK_STATE_REPORT_DATA
from homeassistant.util import dt


async def async_setup(hass, config):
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

    for service, action in (('registrations', registrations), ('compile_stats', compile_stats),
                            ('report_times', report_times)):
        hass.services.async_register('pf_qualification', service, action,
                                     supports_response=SupportsResponse.ONLY)
    return True
