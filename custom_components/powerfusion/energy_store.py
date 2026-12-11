"""One private atomic ledger, backward-readable by alpha.2."""
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
import json
from math import isfinite
import zlib

from homeassistant.util.file import write_utf8_file_atomic

from .longitudinal import Horizons

MAX_CONTROL_BYTES = 524_288
_MISSING = object()


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0., _MISSING
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("invalid energy ledger version")
    total = data.get("total_wh")
    if type(total) not in (float, int) or not 0 <= total < 1e15 or not isfinite(total):
        raise ValueError("invalid energy ledger total")
    return float(total), data.get("longitudinal", _MISSING)


def read_total(path):
    return _read(path)[0]


def read_ledger(path):
    total, encoded = _read(path)
    if encoded is _MISSING:
        return total, None
    try:
        if not isinstance(encoded, str) or len(encoded) > MAX_CONTROL_BYTES:
            raise ValueError("invalid longitudinal checkpoint")
        stream = zlib.decompressobj()
        payload = stream.decompress(b64decode(encoded, validate=True), MAX_CONTROL_BYTES)
        if not stream.eof or stream.unused_data or len(payload) >= MAX_CONTROL_BYTES:
            raise ValueError("invalid compressed longitudinal checkpoint")
        data = json.loads(payload)
        history = Horizons(0., data)
        if any(record is not None and record.estimated_wh > total + 1e-6
               for record in (history.lifetime, history.block)):
            raise ValueError("control exceeds the committed energy")
        return total, data
    except (zlib.error, Base64Error, RecursionError) as err:
        raise ValueError("cannot decode longitudinal checkpoint") from err


def write_total(path, total_wh, observation=None):
    data = {"version": 1, "total_wh": total_wh}
    if observation is not None:
        raw = json.dumps(Horizons.encode(observation), allow_nan=False, separators=(",", ":")).encode()
        if len(raw) >= MAX_CONTROL_BYTES:
            raise ValueError("longitudinal checkpoint exceeds size limit")
        data["longitudinal"] = b64encode(zlib.compress(raw, 1)).decode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_utf8_file_atomic(str(path), json.dumps(data, allow_nan=False), private=True)
