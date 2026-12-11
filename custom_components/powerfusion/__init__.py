"""PowerFusion — passive ZLinky-only integration."""
from pathlib import Path
from math import isfinite
from time import monotonic

from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.hass_dict import HassKey

from .energy_store import read_ledger, read_total
from .observation import ObservedAvailability
from .runtime import Runtime
from .sources import source_device

DOMAIN = "powerfusion"
RELOAD_LATCHES: HassKey[dict[str, tuple[frozenset[str], bool]]] = HassKey("powerfusion.reload_latches")


def ledger_path(hass, entry):
    return Path(hass.config.path(".storage", f"powerfusion.energy.{entry.entry_id}"))


async def async_setup_entry(hass, entry):
    if (device := source_device(hass, entry.data["energy"], entry.data["apparent"])) is None or (
        device != entry.data.get("meter_id")
    ):
        raise ConfigEntryError("PowerFusion requires EAST and SINSTS from the originally configured ZLinky")
    path = ledger_path(hass, entry)
    try:
        total, observation = await hass.async_add_executor_job(read_ledger, path)
    except (OSError, ValueError) as err:
        raise ConfigEntryError("Cannot restore PowerFusion calculated energy; ledger left intact") from err
    latches = hass.data.setdefault(RELOAD_LATCHES, {})
    previous = latches.get(entry.entry_id)
    engine = ObservedAvailability(monotonic(), entry.data["quantum_wh"], total, observation)
    if previous is not None:
        blocked, disputed = previous
        engine.blocked.update(blocked)
        if disputed:
            engine.ratio_disputed = True
            engine.window_failure = "active_apparent_mismatch"
            engine.status = "inconsistent_window"
    runtime = entry.runtime_data = Runtime(hass, path, engine, reattached=previous is not None)

    async def on_stop(_event):
        runtime.stopping = True
        runtime.freeze(monotonic())
        await runtime.flush()

    runtime.subscribe(entry, hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, on_stop))
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])
    remove_legacy_entities(hass, entry)
    latches.pop(entry.entry_id, None)
    return True


async def async_unload_entry(hass, entry):
    runtime = entry.runtime_data
    runtime.freeze(monotonic())
    if not await runtime.flush() or not await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR]):
        runtime.resume_failed_unload(monotonic())
        return False
    await runtime.retire(monotonic())
    # Carry only negative evidence within this Core process. In particular,
    # an explicitly removed state must not look like a first-time absence.
    hass.data.setdefault(RELOAD_LATCHES, {})[entry.entry_id] = (
        frozenset(runtime.engine.blocked), runtime.engine.ratio_disputed)
    return True


async def async_remove_entry(hass, entry):
    if (runtime := getattr(entry, "runtime_data", None)) is not None:
        await runtime.retire(monotonic())
    if (latches := hass.data.get(RELOAD_LATCHES)) is not None:
        latches.pop(entry.entry_id, None)
    await hass.async_add_executor_job(ledger_path(hass, entry).unlink, True)


def remove_legacy_entities(hass, entry):
    registry = er.async_get(hass)
    for key in ("regime", "mean", "factor", "span", "quality"):
        entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}")
        if entity_id is not None:
            registry.async_remove(entity_id)


async def async_migrate_entry(hass, entry):
    if entry.version == 2:
        return True
    if entry.version != 1:
        return False
    device = source_device(hass, entry.data.get("energy", ""), entry.data.get("apparent", ""))
    q = entry.data.get("quantum_wh")
    if device is None or type(q) not in (int, float) or not .001 <= q <= 1000. or not isfinite(q):
        return False
    try:
        await hass.async_add_executor_job(read_total, ledger_path(hass, entry))
    except (OSError, ValueError):
        return False
    # Keep unique ID / registry identity of the former fixed power sensor.
    # Only successful setup removes registry entries for obsolete outputs.
    hass.config_entries.async_update_entry(entry, data={**entry.data, "meter_id": device}, version=2)
    return True
