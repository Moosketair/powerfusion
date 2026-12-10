"""Read-only side-by-side estimates, updated on matched entity reports."""
from datetime import timedelta
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfPower, PERCENTAGE
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util
from .sampling import Reading

DOMAIN='powerfusion'
SPECS=(('fixed','Puissance estimée 60 s', 'watts', 'fixed'),
       ('regime','Puissance estimée adaptative','watts','regime'),
       ('mean','Puissance moyenne EAST 60 s','mean_w','fixed'),
       ('factor','Facteur de puissance adaptatif','pf','regime'),
       ('span','Fenêtre adaptative','span_s','regime'),
       ('quality','État de l’estimation',None,None))


def reading(hass,entity_id):
    state=hass.states.get(entity_id)
    if state is None: return None
    # Do not use the poll time: stable or stalled values must not become fresh.
    when=getattr(state,'last_reported',state.last_updated)
    return Reading(when.timestamp(),state.state,state.attributes.get('unit_of_measurement'))


async def async_setup_entry(hass,entry,async_add_entities):
    sampler=entry.runtime_data
    entities=[FusionSensor(entry,sampler,spec) for spec in SPECS]
    async_add_entities(entities)

    @callback
    def tick(now):
        before=(sampler.status,sampler.last_pair,tuple(sampler.last_result.items()))
        sampler.ingest(dt_util.utcnow().timestamp(),reading(hass,entry.data['energy']),reading(hass,entry.data['apparent']))
        after=(sampler.status,sampler.last_pair,tuple(sampler.last_result.items()))
        if before!=after:
            for entity in entities:
                if getattr(entity,"hass",None) is not None and getattr(entity,"entity_id",None) is not None:
                    entity.async_write_ha_state()
    entry.async_on_unload(async_track_time_interval(hass,tick,timedelta(seconds=1)))


class FusionSensor(SensorEntity):
    _attr_should_poll=False
    _attr_has_entity_name=True
    def __init__(self,entry,sampler,spec):
        key,name,field,model=spec
        self.sampler=sampler
        self.field=field
        self.model=model
        self.key=key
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
