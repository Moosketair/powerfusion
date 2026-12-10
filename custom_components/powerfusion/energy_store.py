"""Private atomic ledger; never persists a timestamp, source or estimate."""
import json
from math import isfinite

from homeassistant.util.file import write_utf8_file_atomic


def read_total(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0.
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("invalid energy ledger version")
    total = data.get("total_wh")
    if type(total) not in (float, int) or not isfinite(total) or not 0 <= total < 1e15:
        raise ValueError("invalid energy ledger total")
    return float(total)


def write_total(path, total_wh):
    path.parent.mkdir(parents=True, exist_ok=True)
    write_utf8_file_atomic(str(path), json.dumps({"version": 1, "total_wh": total_wh},
                                               allow_nan=False), private=True)
