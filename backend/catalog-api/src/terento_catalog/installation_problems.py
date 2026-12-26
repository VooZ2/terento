"""Which failed installations are open problems, and what went wrong.

An open installation problem is work to fix in Terento: its code, its catalog
or its install policy. A failure the watch, its USB link or the user's setup
caused, and that trying again fixes, is not one: it stays in installation
history and in every attempt, failure and success count, but does not enter the
review queue (STATISTICS_CONTRACT "Needs attention").

``WATCH_SIDE_FAILURE_SQL`` and ``is_watch_side_failure`` are the same rule, once
for SQL over ``compatibility_evidence_event`` and once for Admin rows. Only
these exact, reported facts count as watch side; a missing or older fact never
does, so such a failure stays an open problem.

``failure_cause`` names what went wrong in one short sentence for Admin and the
agent read. It reads the stored facts only and never guesses a cause.
"""
from __future__ import annotations

import json
import re
from typing import Any

# PTP-layer transport errors of the pinned libmtp (ptp.h): the watch vanished,
# timed out or failed at USB I/O while the map was being sent.
WATCH_PTP_TRANSPORT_ERRORS = {0x02F9: "watch not found", 0x02FA: "USB timeout", 0x02FF: "USB I/O error"}

WATCH_SIDE_FAILURE_SQL = """(
    (
        write_started IS FALSE
        AND failure_code = 'INSTALL_FAILED_PREFLIGHT_MTP_READ'
        AND failure_context->>'nativeCategory' IN ('session_open', 'detection')
    )
    OR (write_started IS FALSE AND failure_code = 'INSTALL_BLOCKED_INSUFFICIENT_SPACE')
    OR failure_code = 'INSTALL_FAILED_DEVICE_DISCONNECTED'
    OR native_failure_code = 'DEVICE_DISCONNECTED'
    OR failure_context->>'devicePresence' = 'absent'
    OR (
        failure_context->>'nativeCodeNamespace' = 'terento_map_write'
        AND failure_context->>'nativeResultCode' = '-7'
        AND failure_context->>'ptpResponseCode' IN ('761', '762', '767')
    )
    OR (
        failure_context->>'nativeCodeNamespace' = 'terento_map_verify'
        AND failure_context->>'nativeResultCode' = '-9'
    )
)"""

CONFLICTING_APP_NAMES = {
    "garmin_express": "Garmin Express",
    "garmin_express_service": "Garmin Express Service",
    "openmtp": "OpenMTP",
    "macdroid": "MacDroid",
    "android_file_transfer": "Android File Transfer",
    "image_capture": "Image Capture",
}

_CODE_CAUSES = {
    "INSTALL_BLOCKED_SOURCE_VALIDATION_FAILED": "The downloaded map did not match the catalog",
    "INSTALL_BLOCKED_SOURCE_ARTIFACT_INVALID": "The map package could not be unpacked on the Mac",
    "INSTALL_BLOCKED_INSUFFICIENT_SPACE": "Not enough free space on the watch",
    "INSTALL_FAILED_DEVICE_DISCONNECTED": "The watch was disconnected",
    "INSTALL_BLOCKED_UNKNOWN_INSTALL_SIZE": "The catalog has no install size for this map",
    "INSTALL_BLOCKED_UNKNOWN_TARGET": "Terento could not tell which map file to replace",
    "INSTALL_BLOCKED_MAP_IDENTITY_AMBIGUOUS": "Terento could not tell which map file to replace",
    "INSTALL_BLOCKED_EXISTING_MAP_CONFLICT": "A map already on the watch conflicts with this one",
    "INSTALL_BLOCKED_TRANSACTION_ALREADY_RUNNING": "Another Terento operation was already running",
    "INSTALL_BLOCKED_BACKUP_FAILED": "The backup before the update failed",
    "INSTALL_BLOCKED_STABLE_WATCH_IDENTITY_UNAVAILABLE": "The watch did not report a stable identity",
    "INSTALL_BLOCKED_TERENTO_DEVICE_SCOPE": "Install permission did not allow this model",
    "INSTALL_AUTHORIZATION_UNAVAILABLE": "Install permission could not be checked",
    "INSTALL_BLOCKED_VERIFICATION_REQUIRED": "The post-install check did not finish",
    "INSTALL_FAILED_SIZE_MISMATCH": "The map on the watch did not match the downloaded file",
    "INSTALL_FAILED_HASH_MISMATCH": "The map on the watch did not match the downloaded file",
    "INSTALL_FAILED_METADATA_MISMATCH": "The map on the watch did not match the downloaded file",
    "INSTALL_FAILED_REMOTE_FILE_MISSING": "The map file was missing on the watch after writing",
    "INSTALL_FAILED_MANIFEST": "Terento could not save its record of the installed map",
    "INSTALL_FAILED_CLEANUP": "Cleanup after the failed install did not finish",
    "INSTALL_FAILED_INVALID_STATE_TRANSITION": "Terento's install steps ran out of order",
}

_PROTECTION_CAUSES = {
    "target-present-before-write": "A map file with the same name was already on the watch",
    "non-target-object-added": "Safety check: another file appeared on the watch during the install",
    "preexisting-object-removed": "Safety check: a file was removed from the watch during the install",
    "preexisting-object-changed": "Safety check: another watch file changed during the install",
    "inventory-ambiguous": "Safety check: the watch file list could not be read consistently",
    "target-missing": "The new map file was not found on the watch after writing",
    "target-duplicate": "The new map file appeared twice on the watch",
    "target-invalid": "The new map file on the watch did not match what was written",
    "target-filename-mismatch": "The new map file on the watch did not match what was written",
    "target-size-mismatch": "The new map file on the watch did not match what was written",
}

_HELPER_CAUSES = {
    "timeout": "Terento's install helper timed out",
    "process_exit": "Terento's install helper stopped unexpectedly",
    "process_launch_error": "Terento's install helper could not start",
    "request_io_error": "Terento's install helper returned an unreadable answer",
    "response_io_error": "Terento's install helper returned an unreadable answer",
    "decode_error": "Terento's install helper returned an unreadable answer",
    "invalid_response": "Terento's install helper returned an unreadable answer",
}

# How a reviewed failure ends: Terento's fault is planned for an app version and
# later closed as fixed; anything else is closed as not a Terento issue. OTHER is
# for the owner and for a GitHub issue closed without a fix. Older codes stay
# readable on the rows that have them.
RESOLUTION_LABELS = {
    "FIXED": "Fixed",
    "NOT_TERENTO_ISSUE": "Not a Terento issue",
    "OTHER": "Other",
    "DUPLICATE": "Duplicate",
    "HISTORICAL_SUPERSEDED": "Historical / superseded",
    "IDENTITY_CORRECTED": "Identity corrected",
    "LEGACY_PRE_BETA6": "Before beta 6",
}
RESOLUTION_REASONS = ("FIXED", "NOT_TERENTO_ISSUE", "OTHER")
PLANNED_VERSION_PATTERN = r"[1-9][0-9]?\.[0-9]{1,2}\.[0-9]{1,2}"
PLANNED_NOTE_MAX = 500


def plan_target(version: str | None, note: str | None) -> tuple[str | None, str | None]:
    """Validated app version and what its fix solves, or two Nones to undo a plan."""
    version = (version or "").strip() or None
    if version is None:
        return None, None
    note = (note or "").strip()
    if not re.fullmatch(PLANNED_VERSION_PATTERN, version) or not 1 <= len(note) <= PLANNED_NOTE_MAX:
        raise ValueError("a planned fix needs an app version and a note")
    return version, note


def resolution_label(code: Any) -> str:
    return RESOLUTION_LABELS.get(str(code or ""), str(code or "Resolved"))


def _context(result: dict[str, Any]) -> dict[str, Any]:
    value = result.get("failure_context")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _is_failed(result: dict[str, Any]) -> bool:
    return str(result.get("phase_outcome") or "").strip().upper() == "FAILED"


def is_watch_side_failure(result: dict[str, Any]) -> bool:
    """Python mirror of ``WATCH_SIDE_FAILURE_SQL`` for one result row."""
    context = _context(result)
    code = str(result.get("failure_code") or "")
    native = str(result.get("native_failure_code") or "")
    write_not_started = result.get("write_started") is False
    namespace = context.get("nativeCodeNamespace")
    result_code = context.get("nativeResultCode")
    return bool(
        (write_not_started and code == "INSTALL_FAILED_PREFLIGHT_MTP_READ"
         and context.get("nativeCategory") in {"session_open", "detection"})
        or (write_not_started and code == "INSTALL_BLOCKED_INSUFFICIENT_SPACE")
        or code == "INSTALL_FAILED_DEVICE_DISCONNECTED"
        or native == "DEVICE_DISCONNECTED"
        or context.get("devicePresence") == "absent"
        or (namespace == "terento_map_write" and result_code == -7
            and context.get("ptpResponseCode") in WATCH_PTP_TRANSPORT_ERRORS)
        or (namespace == "terento_map_verify" and result_code == -9)
    )


def _watch_link_cause(context: dict[str, Any]) -> str:
    if context.get("nativeCategory") == "detection":
        return "The watch was not found before writing"
    apps = context.get("conflictingApps")
    if isinstance(apps, list) and apps:
        names = ", ".join(CONFLICTING_APP_NAMES.get(str(app), str(app)) for app in apps)
        return f"The watch was busy: {names} was running"
    if isinstance(apps, list):
        return "The watch did not answer before writing (no other app was running)"
    return "The watch did not answer before writing"


def failure_cause(result: dict[str, Any]) -> str | None:
    """One short sentence naming what went wrong, or None when unknown."""
    if not _is_failed(result):
        return None
    context = _context(result)
    code = str(result.get("failure_code") or "")
    stage = str(result.get("failure_stage") or "").strip().casefold()
    namespace = context.get("nativeCodeNamespace")
    result_code = context.get("nativeResultCode")
    protection = context.get("protection") if isinstance(context.get("protection"), dict) else {}

    if code == "INSTALL_FAILED_DEVICE_DISCONNECTED" or result.get("native_failure_code") == "DEVICE_DISCONNECTED" \
            or context.get("devicePresence") == "absent":
        return "The watch was disconnected"
    if code == "INSTALL_FAILED_PREFLIGHT_MTP_READ":
        category = context.get("nativeCategory")
        if category in {"session_open", "detection"}:
            return _watch_link_cause(context)
        if category in {"storage_read", "inventory_read", "object_read"}:
            return "Terento could not read the watch's files before writing"
        if category == "allocation":
            return "The Mac ran out of memory while reading the watch"
    if namespace == "terento_map_write" and result_code == -7:
        ptp = context.get("ptpResponseCode")
        if ptp in WATCH_PTP_TRANSPORT_ERRORS:
            return f"The watch failed while the map was written ({WATCH_PTP_TRANSPORT_ERRORS[ptp]})"
        if ptp is not None:
            return f"The watch refused the map write (PTP 0x{ptp:04X})"
        if context.get("writeFailureStep") is None:
            return "Writing the map failed; this app version did not report why"
    if namespace == "terento_map_write" and result_code == -25:
        return "Terento refused to write the map (internal safety check)"
    if namespace == "terento_map_verify":
        if result_code == -9:
            return "The watch failed to return the map during the post-install check"
        if result_code == -11:
            return "The map on the watch differs from the downloaded file"
        if result_code == -8:
            return "The watch could not be reopened for the post-install check"
    reason = protection.get("protectionReason")
    if reason in _PROTECTION_CAUSES:
        folder = protection.get("affectedFolder")
        cause = _PROTECTION_CAUSES[reason]
        return f"{cause} ({folder})" if folder and reason in {
            "non-target-object-added", "preexisting-object-removed", "preexisting-object-changed",
        } else cause
    if context.get("resultKind") in _HELPER_CAUSES:
        return _HELPER_CAUSES[str(context["resultKind"])]
    if code in _CODE_CAUSES:
        return _CODE_CAUSES[code]
    if stage == "source-validation":
        return _CODE_CAUSES["INSTALL_BLOCKED_SOURCE_VALIDATION_FAILED"]
    if stage == "extract":
        return _CODE_CAUSES["INSTALL_BLOCKED_SOURCE_ARTIFACT_INVALID"]
    if str(result.get("native_failure_code") or "") == "READBACK_FAILED":
        return "The post-install check failed; this app version did not report why"
    return None


def operation_failure_cause(results: list[dict[str, Any]]) -> str | None:
    """Cause of an operation: its first open-problem failure, else its first failure."""
    failed = [result for result in results if _is_failed(result)]
    ordered = [result for result in failed if not is_watch_side_failure(result)] + [
        result for result in failed if is_watch_side_failure(result)
    ]
    for result in ordered:
        cause = failure_cause(result)
        if cause:
            return cause
    return None
