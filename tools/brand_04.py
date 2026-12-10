"""Reproduce the original geometric PowerFusion icon (no external asset)."""
from pathlib import Path
import struct
import zlib

SIZE = 256
BOLT = ((149, 27), (70, 145), (117, 145), (104, 229), (183, 109), (135, 109))


def inside(x, y):
    a = BOLT[-1]
    odd = False
    for b in BOLT:
        if (a[1] > y) != (b[1] > y):
            odd ^= x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]
        a = b
    return odd


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def icon():
    rows = bytearray()
    for y in range(SIZE):
        rows.append(0)
        for x in range(SIZE):
            if inside(x + .5, y + .5):
                rows.extend((255, 207, 72, 255))
            elif (x + .5 - 128)**2 + (y + .5 - 128)**2 < 128**2:
                rows.extend((18, 60, 75, 255))
            else:
                rows.extend((0, 0, 0, 0))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", SIZE, SIZE, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "custom_components/powerfusion/brand/icon.png"
    path.parent.mkdir(exist_ok=True)
    with path.open("xb") as out:
        out.write(icon())
