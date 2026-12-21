"""Privacy-minimised app first-run funnel events (contracts/APP_FUNNEL_CONTRACT.md).

A funnel event records that one app session reached a pre-install stage with
an outcome. It carries no serial, Unit ID, account, path, IP or persistent
user/device identifier; ``sessionId`` is random per app launch and never
persisted by the app.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from .failure_context import CONFLICTING_APPS
from .telemetry import (
    EARLIEST_EVENT_TIME, SEMVER_RELEASE_LABEL, is_local_release_label, validate_release_label,
)

MAX_FUNNEL_EVENT_BYTES = 4 * 1024
FUNNEL_SCHEMA_VERSION = 1
ALLOWED_FUNNEL_KEYS = frozenset({
    "schemaVersion", "id", "sessionId", "occurredAt", "appBuild", "releaseLabel",
    "stage", "outcome", "baseModel", "droppedPackageCount",
    "conflictingApps", "holderKind", "usbProductId", "usbInterfaceClass", "catalogFailureReason",
})
REQUIRED_FUNNEL_KEYS = frozenset({
    "schemaVersion", "id", "sessionId", "occurredAt", "appBuild", "releaseLabel", "stage", "outcome",
})
FUNNEL_OUTCOMES: dict[str, frozenset[str]] = {
    "DEVICE_CONNECT": frozenset({
        "CONNECTED", "TIMEOUT_NO_USB", "TIMEOUT_USB_PRESENT", "BUSY", "MULTIPLE_DEVICES",
        "NOT_MTP_MODE", "DISCONNECTED", "FAILED",
    }),
    "AUTHORIZATION": frozenset({
        "APPROVED", "PENDING", "OUT_OF_SCOPE", "UNKNOWN_MODEL", "AMBIGUOUS",
        "CATALOG_UNAVAILABLE", "UPDATE_REQUIRED",
    }),
    "CATALOG": frozenset({"REMOTE", "REMOTE_PARTIAL", "BUNDLED_FALLBACK", "UPDATE_REQUIRED"}),
    "INSTALL_BLOCKED": frozenset({
        "AUTHORIZATION", "DEVICE_STORAGE", "MAC_STORAGE", "CATALOG_UNVERIFIED", "LOCAL_CAPABILITY", "OTHER",
    }),
    # Apps newer than 1.2.2: the "Reconnect your device" wait after a stop
    # before any write (shown, then how it ended).
    "RECONNECT_WAIT": frozenset({"SHOWN", "RESUMED", "CANCELLED", "TIMED_OUT", "DIFFERENT_DEVICE"}),
}
# Measurement fields (apps newer than 1.3.1; migration 104). Each belongs to
# one stage/outcome pair and is a closed set or a model-level USB code: no
# app name, path, bundle identifier, serial number or device identifier.
#
# With DEVICE_CONNECT=BUSY: ``conflictingApps`` is the same closed list as in
# the installation failure context (apps that can hold a Garmin and were
# running on the Mac; [] = checked, none running; a running app is a
# candidate, not proof that it held the watch). ``holderKind`` says what the
# app learned about who holds the watch's USB interface.
FUNNEL_HOLDER_KINDS = ("registry_owner", "candidate_running", "none", "unknown")
# With DEVICE_CONNECT=NOT_MTP_MODE: ``usbProductId`` is the USB product ID of
# the Garmin (USB vendor 0x091E) device that was plugged in, and
# ``usbInterfaceClass`` the kind of USB interfaces it offered, read on the Mac
# without any request to the device.
FUNNEL_USB_INTERFACE_CLASSES = ("mass_storage_08", "still_image_06", "vendor_ff", "mixed", "unknown")
# With CATALOG=BUNDLED_FALLBACK: why the built-in catalog copy was used.
# ``offline`` no network connection, ``timeout`` no answer in time,
# ``http_error`` an HTTP error status, ``invalid_response`` an answer that is
# not a catalog document, ``incompatible`` a catalog this app version cannot
# use, ``unavailable`` any other failure. Never a URL, status text or message.
FUNNEL_CATALOG_FAILURE_REASONS = (
    "unavailable", "incompatible", "offline", "timeout", "http_error", "invalid_response",
)
_USB_PRODUCT_ID_MAX = 0xFFFF
# field -> (stage, outcome, closed set); the closed set is None for usbProductId.
FUNNEL_MEASUREMENT_FIELDS: dict[str, tuple[str, str, tuple[str, ...] | None]] = {
    "conflictingApps": ("DEVICE_CONNECT", "BUSY", CONFLICTING_APPS),
    "holderKind": ("DEVICE_CONNECT", "BUSY", FUNNEL_HOLDER_KINDS),
    "usbProductId": ("DEVICE_CONNECT", "NOT_MTP_MODE", None),
    "usbInterfaceClass": ("DEVICE_CONNECT", "NOT_MTP_MODE", FUNNEL_USB_INTERFACE_CLASSES),
    "catalogFailureReason": ("CATALOG", "BUNDLED_FALLBACK", FUNNEL_CATALOG_FAILURE_REASONS),
}
_UUID_TEXT = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_POSTGRES_INTEGER_MAX = 2_147_483_647


class FunnelValidationError(ValueError):
    pass


def _uuid(value: Any, code: str) -> str:
    if not isinstance(value, str) or not _UUID_TEXT.fullmatch(value):
        raise FunnelValidationError(code)
    return str(UUID(value))


def validate_funnel_event(raw: bytes) -> dict[str, Any]:
    """Return a normalized funnel event or raise ``FunnelValidationError`` (HTTP 400)."""
    if not raw or len(raw) > MAX_FUNNEL_EVENT_BYTES:
        raise FunnelValidationError("payload_size")
    try:
        event = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FunnelValidationError("invalid_json") from exc
    if not isinstance(event, dict):
        raise FunnelValidationError("invalid_json")
    if set(event) - ALLOWED_FUNNEL_KEYS:
        raise FunnelValidationError("unknown_fields")
    # Optional fields encoded as null are treated as omitted.
    event = {key: value for key, value in event.items() if value is not None or key in REQUIRED_FUNNEL_KEYS}
    if REQUIRED_FUNNEL_KEYS - set(event):
        raise FunnelValidationError("missing_fields")
    if type(event["schemaVersion"]) is not int or event["schemaVersion"] != FUNNEL_SCHEMA_VERSION:
        raise FunnelValidationError("unsupported_schema")
    normalized: dict[str, Any] = {
        "id": _uuid(event["id"], "invalid_id"),
        "sessionId": _uuid(event["sessionId"], "invalid_sessionId"),
    }
    occurred_at = event["occurredAt"]
    if not isinstance(occurred_at, str):
        raise FunnelValidationError("invalid_occurredAt")
    try:
        timestamp = datetime.fromisoformat(occurred_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise FunnelValidationError("invalid_occurredAt") from exc
    if timestamp.tzinfo is None or timestamp.utcoffset() != timezone.utc.utcoffset(None) or timestamp < EARLIEST_EVENT_TIME:
        raise FunnelValidationError("invalid_occurredAt")
    normalized["occurredAt"] = timestamp.astimezone(timezone.utc)
    app_build = event["appBuild"]
    if not isinstance(app_build, str) or not app_build.strip() or len(app_build) > 80 or _unsafe_text(app_build):
        raise FunnelValidationError("invalid_appBuild")
    normalized["appBuild"] = app_build
    try:
        normalized["releaseLabel"] = validate_release_label(event["releaseLabel"])
    except ValueError as exc:
        raise FunnelValidationError("invalid_releaseLabel") from exc
    normalized["isLocalTest"] = is_local_release_label(normalized["releaseLabel"])
    stage, outcome = event["stage"], event["outcome"]
    if not isinstance(stage, str) or stage not in FUNNEL_OUTCOMES:
        raise FunnelValidationError("invalid_stage")
    if not isinstance(outcome, str) or outcome not in FUNNEL_OUTCOMES[stage]:
        raise FunnelValidationError("invalid_outcome")
    normalized["stage"], normalized["outcome"] = stage, outcome
    base_model = event.get("baseModel")
    if base_model is not None:
        if not (stage == "AUTHORIZATION" or (stage == "DEVICE_CONNECT" and outcome == "CONNECTED")):
            raise FunnelValidationError("unexpected_baseModel")
        if (
            not isinstance(base_model, str) or not base_model.strip() or len(base_model) > 80
            or base_model != base_model.strip() or _unsafe_text(base_model)
        ):
            raise FunnelValidationError("invalid_baseModel")
    normalized["baseModel"] = base_model
    dropped = event.get("droppedPackageCount")
    if dropped is not None:
        if not (stage == "CATALOG" and outcome == "REMOTE_PARTIAL"):
            raise FunnelValidationError("unexpected_droppedPackageCount")
        if type(dropped) is not int or not 0 <= dropped <= _POSTGRES_INTEGER_MAX:
            raise FunnelValidationError("invalid_droppedPackageCount")
    normalized["droppedPackageCount"] = dropped
    for field, (field_stage, field_outcome, allowed) in FUNNEL_MEASUREMENT_FIELDS.items():
        value = event.get(field)
        if value is not None:
            if (stage, outcome) != (field_stage, field_outcome):
                raise FunnelValidationError(f"unexpected_{field}")
            if field == "conflictingApps":
                if (
                    not isinstance(value, list) or len(value) > len(CONFLICTING_APPS)
                    or any(not isinstance(app, str) or app not in CONFLICTING_APPS for app in value)
                    or len(set(value)) != len(value)
                ):
                    raise FunnelValidationError(f"invalid_{field}")
                # Stored in the closed list's order, whatever order was sent.
                value = [app for app in CONFLICTING_APPS if app in value]
            elif field == "usbProductId":
                if type(value) is not int or not 0 <= value <= _USB_PRODUCT_ID_MAX:
                    raise FunnelValidationError(f"invalid_{field}")
            elif not isinstance(value, str) or value not in (allowed or ()):
                raise FunnelValidationError(f"invalid_{field}")
        normalized[field] = value
    return normalized


def release_version_order(version: str) -> tuple[Any, ...]:
    """SemVer precedence of a release label without build metadata (a release
    sorts above its prereleases; numeric identifiers below alphanumeric)."""
    match = SEMVER_RELEASE_LABEL.fullmatch(version)
    if match is None:
        return ((-1, -1, -1), False, [], version)
    prerelease = version.partition("-")[2]
    return (
        tuple(int(part) for part in match.groups()), not prerelease,
        [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in prerelease.split(".") if part],
        version,
    )


def _unsafe_text(value: str) -> bool:
    return (
        "/Users/" in value or "file://" in value
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    )
