"""Writes synthetic T-MZ IMG/ZIP fixtures; no map data is stored in the repo.

Each IMG mirrors the layout measured on the author's files (2026-12-21): the
title in the 20-byte field at 0x49 with an empty continuation at 0x65, the
build date at 0x39 and one 00000042.MDR FAT record. Each ZIP mirrors a
published archive: gmapsupp.img first, then gmapsupp_search.img and
osmmap_license.txt. meta.json gives the download size, IMG size and CRC-32 a
catalog proof would carry. Variants change one fact each.
"""
import json
import struct
import sys
import zipfile
import zlib
from pathlib import Path

DEFLATED = zipfile.ZIP_DEFLATED


def img(title, date=(2026, 12, 20), fid=42, more="", size=65536):
    data = bytearray(size)
    data[0x10:0x16], data[0x41:0x47] = b"DSKIMG", b"GARMIN"
    data[0x39:0x3B] = struct.pack("<H", date[0])
    data[0x3B], data[0x3C] = date[1], date[2]
    data[0x49:0x5D] = title.encode("ascii").ljust(20, b" ")
    data[0x65:0x83] = more.encode("ascii").ljust(30, b" ")
    data[0x61], data[0x62] = 9, 0
    data[0x400] = 1
    data[0x401:0x40C] = b" " * 11
    data[0x600] = 1
    data[0x601:0x60C] = f"{fid:08d}MDR".encode()
    return bytes(data)


MAIN = img("OSM Japan")
CONTOURS = img('"Japan OSM"')
SEARCH = img("OSM Japan", size=8192)


def entries(payload=MAIN, name="gmapsupp.img", extra=(), method=DEFLATED):
    return [(name, payload, method), ("gmapsupp_search.img", SEARCH, DEFLATED),
            ("osmmap_license.txt", b"ODbL", DEFLATED), *extra][:3 + len(extra)]


def main(target):
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)
    variants = {
        "gmapsupp_261218.zip": entries(),
        "gmapsupp_261218cntr.zip": entries(CONTOURS),
        "bad-fourth-entry.zip": entries(extra=[("readme.txt", b"readme", DEFLATED)]),
        "bad-side-file.zip": [("gmapsupp.img", MAIN, DEFLATED), ("old.img", SEARCH, DEFLATED)],
        "bad-stored.zip": entries(method=zipfile.ZIP_STORED),
        "bad-path.zip": entries(name="garmin/gmapsupp.img"),
        "bad-family.zip": entries(img("OSM Japan", fid=43)),
        "bad-title.zip": entries(img("OSM Japan 2")),
        "bad-continuation.zip": entries(img("OSM Japan", more="x")),
        "bad-date.zip": entries(img("OSM Japan", date=(2026, 12, 21))),
    }
    meta = {}
    for name, files in variants.items():
        with zipfile.ZipFile(target / name, "w") as archive:
            for entry, data, method in files:
                info = zipfile.ZipInfo(entry, (2026, 12, 20, 0, 0, 0))
                info.compress_type = method
                archive.writestr(info, data)
        image = files[0][1]
        meta[name] = {"downloadSizeBytes": (target / name).stat().st_size, "installSizeBytes": len(image),
                      "crc32": f"{zlib.crc32(image):08x}"}
    (target / "main.img").write_bytes(MAIN)
    (target / "contours.img").write_bytes(CONTOURS)
    (target / "search.img").write_bytes(SEARCH)
    (target / "meta.json").write_text(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
