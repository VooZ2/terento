"""Temporary, polite download of a provider map for preview rendering only.

Only reviewed provider hosts and path shapes are accepted, redirects are
refused (except Lucky Maps' one redirect to the same file name), the transfer and extraction are size-capped, and every file lives
in a per-job work directory that the caller deletes in ``finally``. Nothing
here is served; the source map is removed as soon as its tiles are drawn.
"""
from __future__ import annotations

import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError
from urllib.parse import unquote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

USER_AGENT = "TerentoCatalog/0.1 (+https://terento.app)"
CHUNK = 1024 * 1024
# A transfer that ends early continues from the last byte received.
MAX_RESUMES = 8
RESUME_PAUSE_SECONDS = 5

ALLOWED_SOURCES: dict[str, tuple[set[str], re.Pattern[str]]] = {
    "freizeitkarte": (
        {"download.freizeitkarte-osm.de", "freizeitkarte-osm.de"},
        re.compile(r"/garmin/[^/]+/[^/]+_gmapsupp\.img\.zip"),
    ),
    "opentopomap": (
        {"garmin.opentopomap.org"},
        re.compile(r"/[a-z-]+/[a-z0-9-]+/otm-[a-z0-9-]+\.zip"),
    ),
    "maprando": (
        {"ravenfeld.fr"},
        re.compile(r"/MapRando/[^/]+/MapRando_[^/]+\.img"),
    ),
    "bbbike": (
        {"data.bbbike.org"},
        re.compile(r"/osm/garmin/(?:region|example)/[a-z0-9/_-]+\.osm\.garmin-(?:bbbike|ontrail|opentopo)-latin1\.zip"),
    ),
    # Main IMG and its paired contour IMG (preview overlay); the author agreed
    # to short-lived preview copies on 2026-11-18 despite robots.txt.
    "luckymaps": (
        {"luckymaps.ch"},
        re.compile(r"/assets/maps/(?:[A-Za-z0-9][A-Za-z0-9._-]*/){0,3}[A-Za-z0-9][A-Za-z0-9_-]*\.img"),
    ),
    # GPS editions only (never the BaseCamp _pc/_gmap archives). Preview
    # rendering stays off until the author has agreed to preview downloads.
    "openfietsmap": (
        {"ligfietser.dev.openstreetmap.org"},
        re.compile(r"/openfietsmap/(?:benelux/full/OpenFietsMap\.zip|benelux/light/OpenFietsMap_light\.zip"
                   r"|(?:germany/OFM_DE|Alps/OFM_Alps|Atlantic/OFM_Atlantic|Baleares/OFM_Baleares"
                   r"|Iceland/OFM_Iceland)\([0-9]{2}-[0-9]{2}-20[0-9]{2}_gps\)\.zip"
                   r"|EU_20[0-9]{2}/[0-9]{4}/GPS/OFM\(EU20[0-9]{2}_(?:GB|N|W|C|SW|SE|E)_GPS\)\.zip)"),
    ),
    # The map without contour lines only (the preview style).
    "tmz": (
        {"tmz.skr.jp"},
        re.compile(r"/data/gmap/gmapsupp_[0-9]{6}\.zip"),
    ),
    # Main styles only; WARSTWICE contour lines are not a preview style.
    "osmapa": (
        {"osmapa-garmin.las.org.pl"},
        re.compile(r"/products/OSMapaPL(?:ext)?-(?:PODSTAWOWA|OGONKI|LIGHT)-20[0-9]{6}V[0-9]+\.[0-9]+_IMG\.zip"),
    ),
}


class AcquisitionError(RuntimeError):
    def __init__(self, code: str, message: str, *, retry_not_before: datetime | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.retry_not_before = retry_not_before


@dataclass(frozen=True)
class Limits:
    max_source_bytes: int
    min_free_bytes: int


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib hook
        raise AcquisitionError("redirect_refused", "Source redirect requires review")


class _LuckyMapsRedirect(HTTPRedirectHandler):
    """Lucky Maps answers a full GET with one 302 to the same file name in
    another reviewed folder on luckymaps.ch (the author's download statistics,
    live 2026-12-05). Only that one redirect is followed."""

    def __init__(self, source_url: str) -> None:
        super().__init__()
        self.source_url = source_url
        self.followed = False

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib hook
        if self.followed or newurl == self.source_url:
            raise AcquisitionError("redirect_refused", "Source redirect requires review")
        reviewed_url("luckymaps", newurl)
        if PurePosixPath(urlparse(newurl).path).name != PurePosixPath(urlparse(self.source_url).path).name:
            raise AcquisitionError("redirect_refused", "Source redirect names another file")
        self.followed = True
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def reviewed_url(provider_id: str, url: str) -> str:
    rule = ALLOWED_SOURCES.get(provider_id)
    parsed = urlparse(url)
    path = unquote(parsed.path)
    if (
        rule is None
        or parsed.scheme != "https"
        or parsed.hostname not in rule[0]
        or parsed.username or parsed.password or parsed.port
        or parsed.query or parsed.fragment
        or any(part in {".", ".."} for part in path.split("/"))
        or not rule[1].fullmatch(path)
    ):
        raise AcquisitionError("unreviewed_source", "Source URL is outside the reviewed provider paths")
    return url


def ensure_free_space(directory: Path, needed: int, limits: Limits) -> None:
    free = shutil.disk_usage(directory).free
    if free - needed < limits.min_free_bytes:
        raise AcquisitionError(
            "disk_space",
            f"Not enough free disk space: {free} bytes free, {needed} needed, "
            f"{limits.min_free_bytes} must stay free",
        )


def download(
    provider_id: str,
    url: str,
    destination: Path,
    *,
    expected_bytes: int,
    limits: Limits,
    opener=None,
    timeout_seconds: int = 60,
) -> Path:
    reviewed_url(provider_id, url)
    cap = min(limits.max_source_bytes, max(expected_bytes, 1) * 2 + CHUNK)
    if expected_bytes > limits.max_source_bytes:
        raise AcquisitionError("too_large", f"Source is {expected_bytes} bytes; limit is {limits.max_source_bytes}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    ensure_free_space(destination.parent, cap, limits)
    opener = opener or build_opener(_LuckyMapsRedirect(url) if provider_id == "luckymaps" else _NoRedirect())
    written, total, validator = 0, None, None
    try:
        with destination.open("wb") as handle:
            for attempt in range(MAX_RESUMES + 1):
                headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
                if attempt:
                    time.sleep(RESUME_PAUSE_SECONDS)
                    headers |= {"Range": f"bytes={written}-", "If-Range": validator}
                started_at, cut = written, None
                with opener.open(Request(url, headers=headers), timeout=timeout_seconds) as response:
                    if attempt:
                        if (response.status != 206
                                or response.headers.get("Content-Range") != f"bytes {written}-{total - 1}/{total}"):
                            raise AcquisitionError("source_changed", "Source could not be continued after a cut")
                    else:
                        length = response.headers.get("Content-Length") or ""
                        total = int(length) if length.isdigit() else None
                        validator = _range_validator(response.headers)
                        # A redirected source continues at the file it led to.
                        url = reviewed_url(provider_id, response.geturl())
                    while True:
                        try:
                            # read1 keeps what arrived before a reset.
                            chunk = response.read1(CHUNK)
                        except (OSError, HTTPException) as error:
                            cut = error
                            break
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > cap:
                            raise AcquisitionError("too_large", f"Source exceeded {cap} bytes")
                        handle.write(chunk)
                if cut is None and (total is None or written >= total):
                    break
                # http.client reports a connection closed early as a normal end.
                if total is None or validator is None or written == started_at or attempt == MAX_RESUMES:
                    raise AcquisitionError(
                        "incomplete", f"Source ended after {written} of {total or 'unknown'} bytes") from cut
    except HTTPError as error:
        destination.unlink(missing_ok=True)
        if error.code == 429:
            raise AcquisitionError(
                "rate_limited", "Provider rate limit reached",
                retry_not_before=_retry_after(error.headers.get("Retry-After") if error.headers else None),
            ) from error
        raise AcquisitionError("http_error", f"Provider returned HTTP {error.code}") from error
    except AcquisitionError:
        destination.unlink(missing_ok=True)
        raise
    except (OSError, HTTPException) as error:
        destination.unlink(missing_ok=True)
        raise AcquisitionError("network_error", f"Source could not be downloaded: {error}") from error
    if written == 0:
        destination.unlink(missing_ok=True)
        raise AcquisitionError("empty_source", "Source was empty")
    return destination


def _range_validator(headers) -> str | None:
    """The If-Range value that keeps a continued download on the same file."""
    etag = headers.get("ETag") or ""
    return etag if etag.startswith('"') else headers.get("Last-Modified")


def extract_img(archive: Path, work_dir: Path, limits: Limits) -> Path:
    """Return the Garmin IMG inside ``archive`` (or ``archive`` itself)."""
    if archive.suffix.lower() == ".img":
        return archive
    try:
        with zipfile.ZipFile(archive) as bundle:
            members = [
                info for info in bundle.infolist()
                if not info.is_dir() and info.filename.lower().endswith(".img")
            ]
            if not members:
                raise AcquisitionError("no_img", "Archive contains no Garmin IMG")
            preferred = [info for info in members if PurePosixPath(info.filename).name.lower() == "gmapsupp.img"]
            member = (preferred or sorted(members, key=lambda info: info.file_size, reverse=True))[0]
            if member.file_size > limits.max_source_bytes:
                raise AcquisitionError("too_large", "Archived map exceeds the size limit")
            ensure_free_space(work_dir, member.file_size, limits)
            target = work_dir / "map.img"
            written = 0
            with bundle.open(member) as source, target.open("wb") as handle:
                while True:
                    chunk = source.read(CHUNK)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > member.file_size or written > limits.max_source_bytes:
                        raise AcquisitionError("too_large", "Archived map is larger than declared")
                    handle.write(chunk)
    except zipfile.BadZipFile as error:
        raise AcquisitionError("bad_archive", "Source is not a valid ZIP archive") from error
    finally:
        archive.unlink(missing_ok=True)
    return target


def _retry_after(value: str | None) -> datetime:
    now = datetime.now(timezone.utc)
    until = now + timedelta(minutes=15)
    if value:
        try:
            if value.strip().isdigit():
                until = now + timedelta(seconds=int(value.strip()))
            else:
                parsed = parsedate_to_datetime(value)
                until = parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError, OverflowError):
            pass
    return max(until, now + timedelta(minutes=5))


def remove_tree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
    if path.exists():  # pragma: no cover - filesystem permission failure
        for root, _dirs, files in os.walk(path):
            for name in files:
                Path(root, name).unlink(missing_ok=True)
