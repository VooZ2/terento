from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

from . import CATALOG_VERSION
from .provider_catalog import acquisition_withheld
from .provider_monitoring import provider_block_reason

# Garmin storage is FAT32: one file cannot exceed 4 GiB - 1 byte.
MAX_INSTALL_FILE_BYTES = 4 * 1024**3 - 1


def build_catalog(
    rows: list[dict[str, Any]],
    updated_at: datetime,
    *,
    contour_mode: str = "off",
    contour_allowlist: set[str] | frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """Build the versioned public contract from database rows.

    Rows without a normalized version or a known download size are kept out of
    the public package list. An install size is intentionally optional: the
    client must block storage approval until it has a measured IMG size when
    this metadata is not available.
    """

    if any("package_id" in row for row in rows):
        return _build_provider_neutral_catalog(
            rows,
            updated_at,
            contour_mode=contour_mode,
            contour_allowlist=contour_allowlist,
        )

    providers: dict[str, dict[str, Any]] = {}
    for row in rows:
        provider_id = row["provider_id"]
        provider = providers.setdefault(
            provider_id,
            {
                "id": provider_id,
                "name": row["provider_name"],
                "adapterId": provider_id,
                "status": "ACTIVE",
                "health": "UNKNOWN",
                "website": row["provider_website"],
                "attribution": row["provider_attribution"],
                "licenseURL": row["provider_license_url"],
                "licenseInformation": row["provider_license_information"],
                "maps": [],
            },
        )

        download_size = row.get("download_size_bytes")
        if download_size is None:
            download_size = row.get("file_size_bytes")
        if row["version_year"] is None or download_size is None:
            continue

        map_document: dict[str, Any] = {
            "id": row["map_id"],
            "region": row["region"],
            "name": row["map_name"],
            "country": row["country"],
            "version": {
                "year": row["version_year"],
                "month": row["version_month"],
            },
            # Keep the legacy field stable while exposing unambiguous fields
            # for new clients. `sizeBytes` is the historical package size.
            "sizeBytes": row.get("file_size_bytes") or download_size,
            "downloadSizeBytes": download_size,
            "installSizeBytes": row.get("install_size_bytes"),
            "sourceURL": row["source_url"],
            "releaseDate": (
                row["release_date"].isoformat()
                if row["release_date"] is not None
                else None
            ),
            "identifier": row["identifier"],
            "providerRegionId": row["identifier"],
            "canonicalRegionId": row["region"],
            "countryCodes": [row["region"]],
            "regionKind": "country",
            "tags": [],
            "capabilities": ["main"],
            "release": f"{row['version_year']:04d}-{row['version_month']:02d}",
            "sourceUrl": row["source_url"],
            "artifacts": [
                {
                    "id": f"{row['map_id']}-main",
                    "kind": "main",
                    "required": True,
                    "sourceUrl": row["source_url"],
                    "sourceURL": row["source_url"],
                    # Native storage planning consumes this field. The
                    # download/archive size remains explicit below.
                    "sizeBytes": row.get("install_size_bytes"),
                    "downloadSizeBytes": download_size,
                    "installSizeBytes": row.get("install_size_bytes"),
                    "checksumSha256": row.get("checksum_sha256"),
                    "checksum": row.get("checksum_sha256"),
                    "contentType": "application/zip",
                    "validationStatus": (
                        "VALIDATED"
                        if row.get("install_size_bytes") is not None
                        else "NOT_VALIDATED"
                    ),
                    "validationState": _native_validation_state(
                        "VALIDATED" if row.get("install_size_bytes") is not None else "NOT_VALIDATED"
                    ),
                }
            ],
        }
        provider["maps"].append(map_document)

    for provider in providers.values():
        provider["maps"].sort(key=lambda item: item["id"])

    return {
        "schemaVersion": 2,
        "catalogVersion": CATALOG_VERSION,
        "updatedAt": _format_timestamp(updated_at),
        "providers": [providers[key] for key in sorted(providers)],
    }


def _build_provider_neutral_catalog(
    rows: list[dict[str, Any]],
    updated_at: datetime,
    *,
    contour_mode: str,
    contour_allowlist: set[str] | frozenset[str],
) -> dict[str, Any]:
    """Serialize the current package/artifact read model.

    The legacy map fields are intentionally retained because the current
    legacy native decoders require them. New consumers should use `release`
    and `artifacts`; `artifact.sizeBytes` is the final install size when it is
    known, while `downloadSizeBytes` is the provider source/archive size.
    """

    providers: dict[str, dict[str, Any]] = {}
    packages: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        if not _contour_is_publishable(
            row,
            contour_mode=contour_mode,
            contour_allowlist=contour_allowlist,
        ):
            continue
        provider_id = str(row["provider_id"])
        download_block = provider_block_reason(row.get("provider_status") or "ACTIVE",
            row.get("provider_download_health"), row.get("provider_last_checked_at"),
            row.get("health_check_interval_hours", 1), retry_at=row.get("health_retry_not_before"))
        provider = providers.setdefault(
            provider_id,
            {
                "id": provider_id,
                "name": row["provider_name"],
                "adapterId": row.get("provider_adapter_id") or provider_id,
                "status": row.get("provider_status") or "ACTIVE",
                "health": row.get("provider_health") or "UNKNOWN",
                "downloadBlockReason": download_block,
                "lastCheckedAt": _format_optional_date(row.get("provider_last_checked_at")),
                "lastSuccessfulCatalogSync": _format_optional_date(
                    row.get("provider_last_catalog_sync")
                ),
                "website": row.get("provider_website"),
                "attribution": row.get("provider_attribution"),
                "licenseURL": row.get("provider_license_url"),
                "licenseInformation": row.get("provider_license_information"),
                "maps": [],
            },
        )
        package_id = row.get("package_id")
        if not package_id or _is_unlisted(row):
            continue
        artifact_id = row.get("artifact_id")
        artifact_source_url = row.get("artifact_source_url")
        artifact_download_size = row.get("artifact_size_bytes")
        if (
            not artifact_id
            or not artifact_source_url
            or artifact_download_size is None
            or (int(artifact_download_size) <= 0 and not (
                provider_id in {"bbbike", "osmapa", "luckymaps", "openfietsmap", "tmz"} and row.get("availability") == "UNAVAILABLE"
                and row.get("artifact_validation_status") == "UNAVAILABLE"))
        ):
            continue
        key = (provider_id, str(package_id))
        package = packages.get(key)
        if package is None:
            release = str(row.get("release") or "unknown")
            normalized_version = _release_version(
                release,
                source_updated_at=row.get("package_source_updated_at"),
            )
            if normalized_version is None:
                # A provider-native release label is not necessarily a
                # calendar version. Do not expose the old technical sentinel
                # (2000-01) when neither the label nor the provider date can
                # establish a comparable version.
                continue
            year, month = normalized_version
            source_size = row.get("artifact_size_bytes")
            download_size = row.get("artifact_download_size_bytes") or source_size
            install_size = row.get("artifact_install_size_bytes")
            package = {
                "id": str(package_id),
                "region": row["package_region"],
                "name": row["package_name"],
                "country": row.get("package_country"),
                "version": {"year": year, "month": month},
                "sizeBytes": download_size or 0,
                "downloadSizeBytes": download_size,
                "installSizeBytes": install_size,
                "sourceURL": row.get("artifact_source_url"),
                "sourceUrl": row.get("artifact_source_url"),
                "releaseDate": _format_optional_date(row.get("package_source_updated_at")),
                "identifier": row.get("provider_region_id"),
                "providerRegionId": row.get("provider_region_id"),
                "canonicalRegionId": row.get("canonical_region_id"),
                "countryCodes": row.get("country_codes") or [],
                "regionKind": row.get("region_kind") or "country",
                "tags": row.get("tags") or [],
                "capabilities": row.get("capabilities") or [],
                "release": release,
                "availability": row.get("availability") or "AVAILABLE",
                "downloadBlockReason": download_block or ("ADMIN_DISABLED" if row.get("downloads_disabled") else None)
                    or ("PACKAGE_UNAVAILABLE" if row.get("availability") not in (None, "AVAILABLE") else None),
                "releaseMetadata": {
                    "releaseId": row.get("release_id"),
                    "versionLabel": row.get("version_label"),
                    "generatedAt": _format_optional_date(row.get("generated_at")),
                    "sourceUpdatedAt": _format_optional_date(row.get("package_source_updated_at")),
                },
                "artifacts": [],
            }
            if provider_id == "luckymaps":
                # Lucky Maps releases are the IMG creation day.
                daily = datetime.strptime(release, "%Y-%m-%d")
                package["version"]["day"] = daily.day
            if provider_id in {"bbbike", "osmapa", "openfietsmap", "tmz"}:
                daily = datetime.strptime(release, "%Y-%m-%d")
                package["version"]["day"] = daily.day
                package["mapType"] = row.get("map_type")
                package["geographicRegionId"] = row.get("geographic_region_id")
            if provider_id == "osmapa":
                # Same-style packages share one Garmin FID: at most one per watch.
                from .osmapa import conflict_group
                package["conflictGroup"] = conflict_group(str(row.get("map_type") or ""))
            if provider_id == "tmz":
                # Both T-MZ maps share one Garmin FID: at most one per watch.
                from .tmz import conflict_group as tmz_conflict_group
                package["conflictGroup"] = tmz_conflict_group(str(row.get("map_type") or ""))
            if provider_id == "maprando":
                try:
                    daily = datetime.strptime(release, "%Y-%m-%d")
                except ValueError:
                    continue
                package["version"]["day"] = daily.day
                # Geography is adapter metadata; database rows intentionally keep
                # the existing schema and legacy provider projections unchanged.
                from .maprando_geography import REGION_GEOGRAPHY
                from .maprando import policy_identity
                slug = str(row.get("provider_region_id") or "")
                _, policy_codes = policy_identity(slug)
                codes, kind = REGION_GEOGRAPHY.get(slug, (policy_codes, "subregion"))
                package["countryCodes"] = list(codes)
                package["regionKind"] = kind
            packages[key] = package
            provider["maps"].append(package)

        if artifact_id:
            install_size = row.get("artifact_install_size_bytes")
            source_size = row.get("artifact_size_bytes")
            artifact = {
                "id": str(artifact_id),
                "kind": row["artifact_kind"],
                "required": bool(row.get("artifact_required", True)),
                "sourceUrl": row["artifact_source_url"],
                "sourceURL": row["artifact_source_url"],
                "sizeBytes": install_size,
                "downloadSizeBytes": source_size,
                "installSizeBytes": install_size,
                "checksumSha256": row.get("artifact_checksum_sha256"),
                "checksum": row.get("artifact_checksum_sha256"),
                "contentType": row.get("artifact_content_type"),
                "validationStatus": row.get("artifact_validation_status") or "NOT_VALIDATED",
                "validationState": _native_validation_state(
                    row.get("artifact_validation_status") or "NOT_VALIDATED"
                ),
            }
            # A failed BBBike/OSMapaPL check keeps its stored proof as evidence, but an
            # unavailable main artifact is published without proof: released
            # clients accept such a package only as one proof-free artifact
            # and otherwise reject the whole catalog.
            bbbike_unavailable_main = (
                provider_id in {"bbbike", "osmapa", "luckymaps", "openfietsmap", "tmz"}
                and str(row.get("artifact_kind") or "") == "main"
                and str(row.get("artifact_validation_status") or "") in ("UNAVAILABLE", "FAILED")
            )
            if row.get("artifact_source_proof") and not bbbike_unavailable_main:
                artifact["sourceProof"] = row["artifact_source_proof"]
                artifact["sourceUpdatedAt"] = _format_optional_date(row.get("artifact_source_updated_at"))
                artifact["installPayloadPath"] = row.get("artifact_install_payload_path")
                source_date = row.get("artifact_source_updated_at")
                if source_date is not None:
                    # Legacy clients require a calendar value for optional artifacts.
                    # This is the contour HTTP source month, never the main release.
                    artifact["version"] = {"year": source_date.year, "month": source_date.month}
            if not any(item["id"] == artifact["id"] for item in package["artifacts"]):
                package["artifacts"].append(artifact)

    for provider in providers.values():
        valid_packages = []
        for package in provider["maps"]:
            package["artifacts"].sort(key=lambda item: (item["kind"] != "main", item["id"]))
            if any(item["kind"] == "main" for item in package["artifacts"]):
                main = next(item for item in package["artifacts"] if item["kind"] == "main")
                # Legacy beta.9 fields must always describe main, regardless of SQL row order.
                package.update(sourceURL=main["sourceURL"], sourceUrl=main["sourceUrl"],
                               sizeBytes=main["downloadSizeBytes"], downloadSizeBytes=main["downloadSizeBytes"],
                               installSizeBytes=main["installSizeBytes"],
                               capabilities=[item["kind"] for item in package["artifacts"]])
                if not package["downloadBlockReason"] and any(
                    item["required"] and item["validationStatus"] in ("FAILED", "UNAVAILABLE")
                    for item in package["artifacts"]
                ):
                    package["downloadBlockReason"] = "PACKAGE_UNAVAILABLE"
                valid_packages.append(package)
            else:
                package.pop("artifacts", None)
        provider["maps"] = sorted(valid_packages, key=lambda item: item["id"])

    return {
        "schemaVersion": 2,
        "catalogVersion": CATALOG_VERSION,
        "updatedAt": _format_timestamp(updated_at),
        "providers": [providers[key] for key in sorted(providers)],
    }


def _is_unlisted(row: dict[str, Any]) -> bool:
    """Owner rule: selection lists show only maps that can be installed.

    russia/Crimea packages and artifacts whose installed file cannot fit on
    FAT32 are not published. A too-large required artifact hides its package
    because the package keeps no main artifact; an optional one only drops out.
    """

    country = row.get("package_country")
    if acquisition_withheld(str(row["provider_id"]), row.get("provider_region_id"),
                            [*(row.get("country_codes") or []), *([country] if country else [])],
                            row.get("canonical_region_id") or row.get("package_region"),
                            row.get("availability")):
        return True
    size = row.get("artifact_install_size_bytes") or row.get("artifact_size_bytes") or 0
    return int(size) > MAX_INSTALL_FILE_BYTES


def _contour_is_publishable(
    row: dict[str, Any],
    *,
    contour_mode: str,
    contour_allowlist: set[str] | frozenset[str],
) -> bool:
    """Keep rollout policy at the public serialization boundary.

    The database may retain shadow health evidence, but the client must never
    receive optional contours while the rollout is off or shadow. A malformed
    mode fails closed to the existing main-only behavior.
    """

    if str(row.get("artifact_kind") or "main").lower() != "contours":
        return True
    if str(row.get("provider_id") or "") == "luckymaps":
        # The OpenTopoMap contour rollout does not govern Lucky Maps, whose
        # contour IMG is validated by its own collector.
        return str(row.get("artifact_validation_status") or "").upper() == "VALIDATED"
    normalized_mode = str(contour_mode or "off").strip().lower()
    if normalized_mode == "public":
        return str(row.get("artifact_validation_status") or "").upper() == "VALIDATED"
    if normalized_mode == "allowlist":
        return (
            str(row.get("package_id") or "") in contour_allowlist
            and str(row.get("artifact_validation_status") or "").upper() == "VALIDATED"
        )
    return False


def _release_version(
    value: str,
    *,
    source_updated_at: Any = None,
) -> tuple[int, int] | None:
    """Return a comparable year/month without inventing a provider version.

    Some providers publish a release sequence such as Freizeitkarte's
    ``2/2026``. That is a provider-native label, not February 2026. When the
    provider also supplies a source date, that date is the authoritative
    comparable version (for example ``2026-05-03`` becomes ``2026-05``).
    """

    if source_updated_at is not None:
        year = getattr(source_updated_at, "year", None)
        month = getattr(source_updated_at, "month", None)
        if (
            isinstance(year, int)
            and isinstance(month, int)
            and _valid_version(year, month)
        ):
            return year, month

    match = re.search(r"\b(20\d{2})[-/.](0?[1-9]|1[0-2])\b", value)
    if match:
        version = int(match.group(1)), int(match.group(2))
        return version if _valid_version(*version) else None

    # `2/2026` is intentionally not reversed to `2026-02`: the first number
    # is a provider release sequence and only the source date can establish
    # the calendar month used for comparisons.
    if re.search(r"\b(?:0?[1-9]|1[0-2])/20\d{2}\b", value):
        return None

    return None


def _valid_version(year: int, month: int) -> bool:
    # 2000-01 was the historical serializer fallback and is never a valid
    # public provider version.
    return year >= 2000 and 1 <= month <= 12 and (year, month) != (2000, 1)


def _native_validation_state(value: str) -> str:
    return {
        "NOT_VALIDATED": "notValidated",
        "VALIDATING": "validating",
        "VALIDATED": "validated",
        "FAILED": "failed",
        "UNAVAILABLE": "unavailable",
    }.get(value, "notValidated")


def _format_optional_date(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def serialize_catalog(catalog: dict[str, Any]) -> bytes:
    return json.dumps(
        catalog,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


def catalog_etag(body: bytes) -> str:
    return f'"{hashlib.sha256(body).hexdigest()}"'


def _format_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )
