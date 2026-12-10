"""Verify the supported ZLinky TIC endpoints using HA registries."""
import re

from homeassistant.helpers import device_registry as dr, entity_registry as er


def source_device(hass, energy, apparent):
    registry = er.async_get(hass)
    entries = [registry.async_get(entity) for entity in (energy, apparent)]
    for entry, channel in zip(entries, ("EAST", "SINSTS")):
        if (entry is None or entry.disabled or entry.platform != "mqtt" or not entry.device_id
                or not re.search(rf"(?:^|_){channel}(?:_zigbee2mqtt)?$", entry.unique_id, re.I)):
            return None
    if entries[0].device_id != entries[1].device_id:
        return None
    device = dr.async_get(hass).async_get(entries[0].device_id)
    if device and device.model_id == "ZLinky_TIC" and (device.manufacturer or "").casefold() == "lixee":
        return device.id
    return None
