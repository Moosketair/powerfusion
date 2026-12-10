"""Opt-in Home Assistant diagnostic download: relative times and energy only.
This deliberately contains a bounded load trace, not entity IDs or credentials.
"""

async def async_get_config_entry_diagnostics(hass, entry):
    sampler=entry.runtime_data
    rows=list(sampler.capture)
    t0=rows[0][0] if rows else 0.
    e0=min((r[1] for r in rows),default=0.)
    return {
        'format':'powerfusion-observations-v1',
        'status':sampler.status,
        'quantum_wh':entry.data['quantum_wh'],
        'sample_count':len(rows),
        'duration_s':round(rows[-1][0]-t0,3) if rows else 0.,
        'sampling':'matched HA report arrival times; not guaranteed meter timestamps',
        'samples':[{'timestamp':round(t-t0,3),'east_wh':round(e-e0,6),'sinsts_va':s} for t,e,s in rows],
    }
