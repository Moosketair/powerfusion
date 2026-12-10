"""Select an active import energy index and apparent import power."""
from math import isfinite

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector
from .sampling import ENERGY_UNITS, APPARENT_UNITS, normalize
from .sources import source_device

DOMAIN='powerfusion'

class PowerFusionConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION=2

    async def async_step_user(self, user_input=None):
        errors={}
        if user_input is not None:
            energy=self.hass.states.get(user_input['energy'])
            apparent=self.hass.states.get(user_input['apparent'])
            if energy is None or normalize(energy.state,energy.attributes.get('unit_of_measurement'),ENERGY_UNITS) is None:
                errors['energy']='invalid_energy'
            elif energy.attributes.get('state_class') != 'total_increasing':
                errors['energy']='invalid_energy'
            if apparent is None or normalize(apparent.state,apparent.attributes.get('unit_of_measurement'),APPARENT_UNITS) is None:
                errors['apparent']='invalid_apparent'
            if user_input['energy']==user_input['apparent']:
                errors['base']='same_source'
            if not isfinite(user_input['quantum_wh']):
                errors['quantum_wh']='invalid_quantum'
            if not errors:
                device = source_device(self.hass, user_input['energy'], user_input['apparent'])
                if device is None:
                    errors['base']='unsupported_source'
                else:
                    await self.async_set_unique_id(user_input['energy']+'|'+user_input['apparent'])
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(title='PowerFusion',data={**user_input, "meter_id": device})
        return self.async_show_form(step_id='user',data_schema=vol.Schema({
            vol.Required('energy'): selector.EntitySelector(selector.EntitySelectorConfig(domain='sensor')),
            vol.Required('apparent'): selector.EntitySelector(selector.EntitySelectorConfig(domain='sensor')),
            vol.Required('quantum_wh',default=1.0):vol.All(vol.Coerce(float),vol.Range(min=.001,max=1000)),
        }),errors=errors)
