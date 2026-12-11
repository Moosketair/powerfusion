"""Aggregate diagnostics only; never export source identifiers or a load trace."""
from .acquisition import MAX_AGE


async def async_get_config_entry_diagnostics(hass, entry):
    runtime = getattr(entry, "runtime_data", None)
    if runtime is None:
        return {"format": "powerfusion-summary-v3", "status": "not_loaded"}
    engine = runtime.engine
    duration = engine.now - engine.started
    result = {
        "format": "powerfusion-summary-v3",
        "status": engine.status,
        "estimator": engine.mode,
        "provisional": True,
        "quantum_wh": engine.quantum,
        "maximum_age_s": MAX_AGE,
        "timestamp_basis": "HA receipt only; no per-field acquisition provenance",
        "reports": dict(engine.counters),
        "session_s": round(duration, 3),
        "session_coverage_pct": round(100 * engine.covered_s / duration, 3) if duration else None,
        "control": {"window_s": round(engine.control.duration_s, 3), "coverage_pct": 100}
        if engine.control is not None else None,
        "storage_error": runtime.storage_error,
    }
    if hasattr(engine, "method"):
        result["method"] = engine.method
        result["apparent_supported"] = engine.va_at is not None
        result["has_uncommitted_energy"] = engine.total_wh != runtime.committed_wh
    if (observation := getattr(runtime, "observation", None)) is not None:
        result["format"] = "powerfusion-summary-v4"
        result["timing"] = observation.telemetry.summary(duration)
        # Do not export the dates, absolute values, or horizon maps visible
        # locally on entities. Counters/states only in downloadable diagnostics.
        result["control_freshness"] = observation.attributes.get("freshness")
        result["control_state"] = observation.current_state
        result["control_reason"] = observation.current_reason
    return result
