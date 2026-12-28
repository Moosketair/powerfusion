"""Fresh setup, independent MQTT sources, actual deadlines and Recorder."""
import json
import sqlite3
import time
from contextlib import closing

import check_04
import check_06
from check import ENTRY, SOURCES, mark, until


def scenario(lab):
    lab.boot()
    lab.onboard()
    core = lab.request("GET", "/api/config")["version"]
    assert core in {"2026.12.1", "2026.12.2"}
    result = lab.request("POST", lab.flow("mqtt"), {
        "broker": "127.0.0.1", "other_settings": {"set_client_cert": False, "set_ca_cert": "off"}})
    assert result["type"] == "create_entry"
    lab.wait_sources()
    a, b = lab.add("a"), lab.add("b")
    ai, bi = lab.entities(a), lab.entities(b)
    assert set(ai) == set(bi) == {"fixed", "energy", "deviation", "error"}
    assert lab.diag(a)["estimator"] == "guarded_additive"
    lab.registrations(2)
    mark(f"Core {core} created two independent entries")
    ea, va = SOURCES["a"]
    eb, vb = SOURCES["b"]
    for i in range(7):
        if i:
            time.sleep(6.)
        lab.set_state(va, 1200 + i % 2)
        lab.set_state(ea, 49701001 + 2*i)
        lab.set_state(vb, 1200 + i % 2)
        lab.set_state(eb, 49701001 + i)
    for ids in (ai, bi):
        assert lab.method(ids) == "additive"
        assert 0 < lab.value(ids["fixed"]) <= 1200
    before = lab.value(ai["fixed"])
    time.sleep(6.)
    lab.set_state(ea, 49701022)
    assert lab.method(ai) == "awaiting_pair" and lab.value(ai["fixed"]) == before
    lab.set_state(va, 4800)
    assert lab.method(ai) == "phase_guard" and 4000 < lab.value(ai["fixed"]) <= 4800
    assert lab.diag(a)["reports"]["phase_confirmed"] == 1
    lab.set_state(va, "unavailable")
    assert lab.value(ai["fixed"]) is None
    mark("additive, delayed pair, phase guard and explicit loss through Core state events")
    time.sleep(6.)
    lab.set_state(eb, 49701009)
    assert lab.method(bi) == "additive"
    until(lambda: lab.method(bi) == "east_mean", "real timer transition", 22)
    assert lab.diag(b)["reports"]["east_on_timer"] == 1
    assert 530 < lab.value(bi["fixed"]) < 650
    until(lambda: lab.value(bi["fixed"]) is None, "bounded EAST expiration", 16)
    assert not lab.diag(b)["storage_error"]
    mark("actual one-second callback, bounded EAST mean, then expiration")
    ledger = lab.path / ".storage" / f"powerfusion.energy.{b}"
    lab.stop()
    raw = ledger.read_bytes()
    total = json.loads(raw)["total_wh"]
    assert total > 0
    with closing(sqlite3.connect(f"file:{lab.path}/home-assistant_v2.db?mode=ro", uri=True)) as db:
        for ids in (ai, bi):
            n = db.execute("SELECT COUNT(*) FROM states JOIN states_meta USING(metadata_id) "
                           "WHERE states_meta.entity_id=? AND states.state NOT IN ('unavailable','unknown')",
                           (ids["fixed"],)).fetchone()[0]
            assert n > 1, n
    lab.boot()
    lab.wait_total(bi, total/1000., "durable total after restart")
    assert lab.entities(a) == ai and lab.entities(b) == bi and ledger.read_bytes() == raw
    assert lab.value(ai["fixed"]) is None and lab.value(bi["fixed"]) is None
    for entry in (a, b):
        lab.request("DELETE", f"{ENTRY}/{entry}")
        assert not lab.entities(entry)
    lab.registrations(0)
    assert not ledger.exists()
    mark("Recorder, restart, exact committed total, no restored power or surviving listeners")


if __name__ == "__main__":
    check_04.VERSION = "0.1.0-alpha.5"
    check_06.main(scenario)
