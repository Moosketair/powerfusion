"""Opt-in Home Assistant diagnostic download: relative times and energy only.
This deliberately contains a bounded load trace, not entity IDs or credentials.
"""

async def async_get_config_entry_diagnostics(hass, entry):
    sampler=getattr(entry,'runtime_data',None)
    rows=list(sampler.capture) if sampler is not None else []
    t0=rows[0][0] if rows else 0.
    offsets={}
    samples=[]
    for t,e,s,segment in rows:
        e0=offsets.setdefault(segment,e)
        samples.append({'timestamp':round(t-t0,3),'east_wh':round(e-e0,6),
                        'sinsts_va':s,'segment':segment})
    return {
        'format':'powerfusion-observations-v2',
        'status':sampler.status if sampler is not None else 'not_loaded',
        'quantum_wh':entry.data['quantum_wh'],
        'sample_count':len(rows),
        'duration_s':round(rows[-1][0]-t0,3) if rows else 0.,
        'sampling':'matched HA state writes; meter timestamps and cache provenance not available',
        'samples':samples,
    }
