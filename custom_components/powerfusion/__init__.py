"""PowerFusion local evaluation integration."""
from homeassistant.const import Platform
from .sampling import Sampler

async def async_setup_entry(hass, entry):
    entry.runtime_data=Sampler(entry.data['quantum_wh'])
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])
    return True

async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR])
