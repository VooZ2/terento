"""T-MZ Japan Garmin maps (romaji labels); bounded original-source metadata only.

One provider, two reviewed full maps of Japan: without and with contour lines.
The author's page https://tmz.skr.jp/data/gmap.html is the index (no JSON).
The author's conditions (written permission 2026-12-07): a clear User-Agent,
credit "T-MZ" and a link to the page, and at most one check a day. So the
nightly collection is the only reader of the page: it reads it once and makes
two ranged GETs (ZIP tail and head, at most 64 KiB each) per file. It never
downloads a full archive, and the separate search IMG in the archive is not
offered.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
import hashlib
import json
import re
import struct
from threading import Event
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zlib

from .collectors.freizeitkarte.range_zip import RangeResponse
from .provider_catalog import TMZ, CatalogArtifact, CatalogPackage, ProviderCollectionError, ProviderSnapshot

INDEX = "https://tmz.skr.jp/data/gmap.html"
FILES = "https://tmz.skr.jp/data/gmap/"
STYLES = ("tmz", "tmz-contours")
NAMES = {"tmz": "Japan", "tmz-contours": "Japan with contours"}
# Reviewed IMG descriptions of the two maps (measured on 2026-11-19 files).
TITLES = {"tmz": "OSM Japan", "tmz-contours": '"Japan OSM"'}
FILENAME = re.compile(r"gmapsupp_([0-9]{6})(cntr)?\.zip")
PAYLOAD = "gmapsupp.img"
# The archive also holds the optional search IMG and the licence text; only
# gmapsupp.img is installed.
OTHER_ENTRIES = frozenset({b"gmapsupp_search.img", b"osmmap_license.txt"})
GEOGRAPHY = "JAPAN"
PROBE_BYTES = 64 * 1024
MAX_INDEX_BYTES = 256 * 1024
MAX_IMG_BYTES = 4 * 1024**3 - 1
HEADER_BYTES = 4096
# The IMG is built a few days after the OSM data date in the file name. The
# release is the build day in the IMG header, the day an installed copy shows.
BUILD_WINDOW = timedelta(days=14)
USER_AGENT = "TerentoCatalog/0.1 (+https://terento.app)"


def source_url(value: str):
    """Return (style, data date) for one reviewed source URL."""
    if not value.startswith(FILES):
        raise ProviderCollectionError("T-MZ source outside reviewed HTTPS path")
    parsed = urlparse(value)
    if parsed.query or parsed.fragment or parsed.username or parsed.port or parsed.params:
        raise ProviderCollectionError("T-MZ source has unreviewed URL components")
    match = FILENAME.fullmatch(value[len(FILES):])
    if not match:
        raise ProviderCollectionError("T-MZ source filename is not reviewed")
    try:
        date = datetime.strptime(match[1], "%y%m%d").replace(tzinfo=timezone.utc)
    except ValueError as error:
        raise ProviderCollectionError("T-MZ source filename date is invalid") from error
    return ("tmz-contours" if match[2] else "tmz"), date


def package_id(style: str) -> str:
    return {"tmz": "tmz-japan", "tmz-contours": "tmz-japan-contours"}[style]


def region_id(style: str) -> str:
    """The app builds its file name on the watch from this ID and keeps the
    ending "_contours" for a contour add-on, so a full map never ends in CONTOURS."""
    return {"tmz": "TMZ-JAPAN", "tmz-contours": "TMZ-JAPAN-CNTR"}[style]


def conflict_group(style: str) -> str:
    """Both maps share one Garmin family ID and tiles: one per watch, never deleted automatically."""
    return "tmz-japan"


class _SourceGateClosed(ProviderCollectionError):
    """HTTP 403/429/5xx: the whole collection stops and keeps the previous snapshot."""


def _gate_closing(error):
    return error.code in (403, 429) or error.code >= 500


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProviderCollectionError("T-MZ source redirect is not reviewed")


class TMZFetcher:
    def __init__(self):
        self.opener = build_opener(_NoRedirect())
        self.rate_limited = Event()

    def _open(self, url, headers=None):
        if url != INDEX:
            source_url(url)
        if self.rate_limited.is_set():
            raise _SourceGateClosed("T-MZ source rate limited; collection makes no further requests")
        request = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        try:
            return self.opener.open(request, timeout=30)
        except HTTPError as error:
            if error.code == 429:
                self.rate_limited.set()
            raise

    def fetch_index(self):
        with self._open(INDEX) as response:
            if response.status != 200 or response.geturl() != INDEX:
                raise ProviderCollectionError("T-MZ index changed source")
            body = response.read(MAX_INDEX_BYTES + 1)
        if len(body) > MAX_INDEX_BYTES:
            raise ProviderCollectionError("T-MZ index exceeded metadata bound")
        try:
            return body.decode("shift_jis")
        except UnicodeDecodeError as error:
            raise ProviderCollectionError("T-MZ index is not Shift_JIS") from error

    def fetch_range(self, url, header):
        requested = re.fullmatch(r"bytes=(?:-([0-9]+)|([0-9]+)-([0-9]+))", header)
        if not requested:
            raise ProviderCollectionError("T-MZ range request is not reviewed")
        with self._open(url, {"Range": header}) as response:
            if response.status != 206 or response.geturl() != url:
                raise ProviderCollectionError("T-MZ metadata requires exact HTTP206")
            match = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)", response.headers.get("Content-Range", ""))
            etag, modified = response.headers.get("ETag"), response.headers.get("Last-Modified")
            if not match or not etag or etag.startswith("W/") or not modified:
                raise ProviderCollectionError("T-MZ source lacks stable range metadata")
            start, end, total = int(match[1]), int(match[2]), int(match[3])
            body = response.read(PROBE_BYTES + 1)
        if requested[1]:
            exact = (start, end) == (max(0, total - int(requested[1])), total - 1)
        else:
            exact = (start, end) == (int(requested[2]), min(int(requested[3]), total - 1))
        if (not exact or end < start or total <= end or end - start + 1 > PROBE_BYTES
                or len(body) != end - start + 1):
            raise ProviderCollectionError("T-MZ source returned invalid Content-Range")
        return RangeResponse(206, start, end, total, body, url), etag, modified

    def inspect(self, url, style):
        return inspect_tmz(url, style, fetcher=self)


class _Links(HTMLParser):
    """Anchors outside HTML comments; the page keeps a placeholder row for
    the next release (gmapsupp_26????.zip) inside a comment."""

    def __init__(self):
        super().__init__(); self.links = []

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.links.append(href)


def discover(html):
    """The newest source of each map; a map missing from the page is not offered."""
    parser = _Links(); parser.feed(html); parser.close()
    found = {}
    for href in parser.links:
        url = urljoin(INDEX, href)
        try:
            style, date = source_url(url)
        except ProviderCollectionError:
            continue  # Old releases, configuration archives and other links are out of scope.
        found.setdefault(style, {}).setdefault(date, set()).add(url)
    if not found:
        raise ProviderCollectionError("T-MZ index lists no reviewed map")
    result = {}
    for style, dates in found.items():
        newest = max(dates)
        if len(dates[newest]) != 1:
            raise ProviderCollectionError(f"T-MZ index has ambiguous {package_id(style)}")
        result[style] = next(iter(dates[newest]))
    return result


@dataclass(frozen=True)
class TMZMeasurement:
    download_size_bytes: int
    install_size_bytes: int | None
    payload_path: str
    generated_at: datetime
    source_proof: dict | None


def _payload_entry(tail, tail_start, total):
    """Parse the central directory: gmapsupp.img first, only reviewed siblings."""
    position = tail.rfind(b"PK\x05\x06")
    if position < 0 or len(tail) - position < 22:
        raise ProviderCollectionError("T-MZ ZIP end record is not in the bounded tail")
    disk, cd_disk, disk_entries, entries, cd_size, cd_offset, comment = struct.unpack("<HHHHIIH", tail[position+4:position+22])
    if (disk or cd_disk or disk_entries != entries or not 1 <= entries <= 1 + len(OTHER_ENTRIES)
            or position + 22 + comment != len(tail) or tail_start + position != cd_offset + cd_size
            or cd_offset < tail_start):
        raise ProviderCollectionError("T-MZ ZIP central directory is not one bounded reviewed set")
    records = tail[cd_offset - tail_start:position]
    names, payload, index = set(), None, 0
    for _ in range(entries):
        record = records[index:index+46]
        if len(record) < 46 or record[:4] != b"PK\x01\x02":
            raise ProviderCollectionError("T-MZ ZIP central directory is invalid")
        (flags, method, crc, compressed, size, name_length, extra_length, comment_length,
         _, _, attributes, local_offset) = struct.unpack("<8xHH4xIIIHHHHHII", record)
        name = records[index+46:index+46+name_length]
        index += 46 + name_length + extra_length + comment_length
        if name in names or (name != PAYLOAD.encode() and name not in OTHER_ENTRIES):
            raise ProviderCollectionError("T-MZ ZIP holds an unreviewed or repeated file")
        names.add(name)
        if name == PAYLOAD.encode():
            unix_type = (attributes >> 16) & 0o170000
            if (flags & 1 or method != 8 or local_offset != 0 or unix_type not in (0, 0o100000)
                    or compressed >= total or not HEADER_BYTES <= size <= MAX_IMG_BYTES or size == 0xFFFFFFFF):
                raise ProviderCollectionError("T-MZ ZIP lacks one unencrypted deflated gmapsupp.img below 4 GiB")
            payload = (crc, compressed, size)
    if index != len(records) or payload is None:
        raise ProviderCollectionError("T-MZ ZIP lacks gmapsupp.img or has trailing data")
    return (*payload, cd_offset)


def _img_header(head, compressed, cd_offset):
    if head[:4] != b"PK\x03\x04":
        raise ProviderCollectionError("T-MZ ZIP local header is invalid")
    flags, method = struct.unpack("<HH", head[6:10])
    name_length, extra_length = struct.unpack("<HH", head[26:30])
    data_start = 30 + name_length + extra_length
    if (head[30:30+name_length] != PAYLOAD.encode() or flags & 1 or method != 8
            or data_start + compressed > cd_offset or data_start >= len(head)):
        raise ProviderCollectionError("T-MZ ZIP local header differs from central directory")
    try:
        header = zlib.decompressobj(-15).decompress(head[data_start:], HEADER_BYTES)
    except zlib.error as error:
        raise ProviderCollectionError("T-MZ IMG prefix does not inflate") from error
    if len(header) != HEADER_BYTES:
        raise ProviderCollectionError("T-MZ IMG prefix is shorter than the reviewed header")
    return header


def header_identity(header):
    """Return (title, creation date, MDR family ID hints) from the first 4 KiB of the IMG."""
    if header[0] != 0 or header[0x10:0x16] != b"DSKIMG" or header[0x41:0x47] != b"GARMIN":
        raise ProviderCollectionError("T-MZ payload lacks unencrypted Garmin IMG header")
    title = header[0x49:0x5D].decode("latin-1").rstrip(" \x00")
    if header[0x65:0x83].decode("latin-1").rstrip(" \x00"):
        raise ProviderCollectionError("T-MZ IMG description is not one reviewed title")
    year, month, day = struct.unpack("<H", header[0x39:0x3B])[0], header[0x3B], header[0x3C]
    try:
        created = datetime(year, month, day, tzinfo=timezone.utc)
    except ValueError as error:
        raise ProviderCollectionError("T-MZ IMG creation date is invalid") from error
    hints = set()
    for offset in range(0x400, HEADER_BYTES, 0x200):
        entry = header[offset:offset+12]
        if entry[0] == 1 and entry[9:12] == b"MDR":
            name = entry[1:9].decode("latin-1")
            if not name.isdigit():
                raise ProviderCollectionError("T-MZ IMG index name is not a Garmin family ID")
            hints.add(int(name))
    return title, created, hints


def inspect_tmz(url, style, *, fetcher=None):
    actual_style, date = source_url(url)
    if actual_style != style:
        raise ProviderCollectionError("T-MZ source identity mismatch")
    fetcher = fetcher or TMZFetcher()
    tail, tail_etag, tail_modified = fetcher.fetch_range(url, f"bytes=-{PROBE_BYTES}")
    total = tail.total_size
    if tail.end != total - 1 or tail.start != max(0, total - PROBE_BYTES):
        raise ProviderCollectionError("T-MZ tail range is not the archive end")
    crc, compressed, size, cd_offset = _payload_entry(tail.body, tail.start, total)
    head, head_etag, head_modified = fetcher.fetch_range(url, f"bytes=0-{min(PROBE_BYTES, total) - 1}")
    if ((head.start, head.end) != (0, min(PROBE_BYTES, total) - 1) or head.total_size != total
            or (head_etag, head_modified) != (tail_etag, tail_modified)):
        raise ProviderCollectionError("T-MZ source changed during inspection")
    title, created, hints = header_identity(_img_header(head.body, compressed, cd_offset))
    if title != TITLES[style] or not date <= created <= date + BUILD_WINDOW or len(hints) != 1:
        raise ProviderCollectionError("T-MZ IMG identity differs from reviewed filename")
    proof = {"sourceURL": url, "etag": tail_etag, "lastModified": tail_modified,
             "downloadSizeBytes": total, "installSizeBytes": size, "payloadPath": PAYLOAD,
             "crc32": f"{crc:08x}", "sourceIdentity": f"tmz:{style}", "mapType": style,
             "familyId": next(iter(hints)), "imgTitle": title, "imgCreatedAt": created.date().isoformat(),
             "generatedAt": created.isoformat(), "headerIdentityValidated": True}
    proof["revision"] = hashlib.sha256(json.dumps(proof, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return TMZMeasurement(total, size, PAYLOAD, created, proof)


class TMZProviderAdapter:
    definition = TMZ

    def __init__(self, *, fetcher=None):
        self.fetcher = fetcher or TMZFetcher()
        self.previous_rows = {}

    def set_previous_rows(self, rows):
        self.previous_rows = {row["package_id"]: row for row in rows
            if row.get("provider_id") == "tmz" and row.get("package_id")}

    def _measure(self, style, url):
        try:
            return self.fetcher.inspect(url, style), None
        except _SourceGateClosed:
            raise
        except HTTPError as error:
            if _gate_closing(error):
                raise _SourceGateClosed(f"T-MZ source returned HTTP {error.code}") from error
            return self._unavailable(style, error)
        except (OSError, ValueError, KeyError, ProviderCollectionError) as error:
            return self._unavailable(style, error)

    def _unavailable(self, style, error):
        # A file that fails validation is never offered; a known package stays
        # listed as unavailable with its previous size and no fresh proof.
        previous = self.previous_rows.get(package_id(style), {})
        date = previous.get("package_source_updated_at")
        if isinstance(date, str):
            date = datetime.fromisoformat(date)
        if not date:
            return None, error
        return TMZMeasurement(previous.get("artifact_size_bytes") or 0, None, PAYLOAD, date, None), error

    def collect(self):
        from .provider_rechecks import check_failure
        try:
            html = self.fetcher.fetch_index()
        except HTTPError as error:
            raise _SourceGateClosed(f"T-MZ index returned HTTP {error.code}") from error
        except URLError as error:
            raise ProviderCollectionError(f"T-MZ index unreachable: {error.reason}") from error
        packages = []
        for style, url in sorted(discover(html).items()):
            measurement, error = self._measure(style, url)
            if measurement is None:
                continue  # No trustworthy release metadata: not a catalog member.
            pid = package_id(style)
            released = measurement.generated_at.date().isoformat()
            identity = region_id(style)
            packages.append(CatalogPackage(
                id=pid, provider_id="tmz", provider_region_id=pid.removeprefix("tmz-"),
                canonical_region_id=identity, name=NAMES[style], region=identity, country="JP",
                release=released, release_id=(measurement.source_proof or {}).get("revision"),
                version_label=released, generated_at=measurement.generated_at,
                source_updated_at=measurement.generated_at,
                availability="UNAVAILABLE" if error else "AVAILABLE", country_codes=("JP",),
                region_kind="country", tags=(style,), capabilities=("main",),
                map_type=style, geographic_region_id=GEOGRAPHY,
                artifacts=(CatalogArtifact(id=pid + "-main", kind="main", source_url=url,
                    size_bytes=measurement.download_size_bytes, install_size_bytes=measurement.install_size_bytes,
                    checksum_sha256=None, content_type="application/zip", required=True,
                    validation_status="UNAVAILABLE" if error else "VALIDATED",
                    install_payload_path=measurement.payload_path, source_updated_at=measurement.generated_at,
                    source_proof=measurement.source_proof,
                    last_check=(check_failure(error) if error else {"status": "VALIDATED", "message": "Source validation passed.",
                        "checkedAt": datetime.now(timezone.utc).isoformat()})),)))
        return ProviderSnapshot(self.definition, tuple(packages), datetime.now(timezone.utc))
