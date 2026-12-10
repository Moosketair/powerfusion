"""Read-only estimates from reports published to the HA state machine."""
from datetime import timedelta
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfPower, PERCENTAGE
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_state_report_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util
from .sampling import Reading

DOMAIN='powerfusion'
SPECS=(('fixed','Puissance estimée 60 s', 'watts', 'fixed'),
       ('regime','Puissance estimée adaptative','watts','regime'),
       ('mean','Puissance moyenne EAST 60 s','mean_w','fixed'),
       ('factor','Facteur de puissance adaptatif','pf','regime'),
       ('span','Fenêtre adaptative','span_s','regime'),
       ('quality','État de l’estimation',None,None))


async def async_setup_entry(hass,entry,async_add_entities):
    sampler=entry.runtime_data
    sources={entry.data[key]:key for key in ('energy','apparent')}
    writers=set()
    entities=[FusionSensor(entry,sampler,spec,writers) for spec in SPECS]
    async_add_entities(entities)

    @callback
    def update(action,*args):
        before=(sampler.status,sampler.last_pair)
        action(dt_util.utcnow().timestamp(),*args)
        after=(sampler.status,sampler.last_pair)
        if before!=after:
            for write in writers:
                write()

    @callback
    def on_report(event):
        state=event.data['new_state']
        reading=None
        if state is not None and not state.attributes.get('restored'):
            reading=Reading(event.time_fired.timestamp(),state.state,state.attributes.get('unit_of_measurement'))
        update(sampler.report,sources[event.data['entity_id']],reading)

    @callback
    def expire(_now):
        update(sampler.expire)

    # Changes and identical writes generate disjoint HA events. Do not seed
    # from snapshots: after reload the old state is not a new report.
    entry.async_on_unload(async_track_state_change_event(hass,sources,on_report))
    entry.async_on_unload(async_track_state_report_event(hass,sources,on_report))
    entry.async_on_unload(async_track_time_interval(hass,expire,timedelta(seconds=1)))


class FusionSensor(SensorEntity):
    _attr_should_poll=False
    _attr_has_entity_name=True
    def __init__(self,entry,sampler,spec,writers):
        key,name,field,model=spec
        self.sampler=sampler
        self.field=field
        self.model=model
        self.key=key
        self.writers=writers
        self._attr_unique_id=f'{entry.entry_id}_{key}'
        self._attr_name=name
        self._attr_device_info=DeviceInfo(identifiers={(DOMAIN,entry.entry_id)},name=entry.title,manufacturer='PowerFusion',model='Alpha local')
        if key in {'fixed','regime','mean'}:
            self._attr_device_class=SensorDeviceClass.POWER
            self._attr_state_class=SensorStateClass.MEASUREMENT
            self._attr_native_unit_of_measurement=UnitOfPower.WATT
            self._attr_suggested_display_precision=0
        else:
            self._attr_entity_category=EntityCategory.DIAGNOSTIC
            if key=='factor':
                self._attr_native_unit_of_measurement=PERCENTAGE
                self._attr_device_class=SensorDeviceClass.POWER_FACTOR
                self._attr_state_class=SensorStateClass.MEASUREMENT
            elif key=='span': self._attr_native_unit_of_measurement='s'

    async def async_added_to_hass(self):
        write=self.async_write_ha_state
        self.writers.add(write)
        self.async_on_remove(lambda: self.writers.discard(write))

    @property
    def available(self):
        return self.key=='quality' or self.sampler.last_result.get(self.model) is not None

    @property
    def native_value(self):
        if self.key=='quality': return self.sampler.status
        result=self.sampler.last_result.get(self.model)
        if result is None: return None
        value=getattr(result,self.field)
        return round(value*100,2) if self.field=='pf' else round(value,1)

    @property
    def extra_state_attributes(self):
        if self.key=='quality':
            return {'paired_observation_timestamp':self.sampler.last_pair,'maximum_skew_s':self.sampler.max_skew,'stale_after_s':self.sampler.max_age}
        if self.key in {'fixed','regime'}:
            result=self.sampler.last_result.get(self.model)
            if result: return {'estimated':True,'window_s':round(result.span_s,1),'observed_energy_wh':round(result.energy_wh,3),'quality':result.status}
        return None
