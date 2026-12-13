from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from .telemetry import EARLIEST_EVENT_TIME, validate_release_label
from .failure_context import validate_event_contexts

MAX_EVENT_BYTES = 16_384
# `custom` is a local IMG source, not a map provider. It is accepted here so
# shared custom installs can contribute device compatibility evidence while
# the client sends only the coarse custom/custom/custom labels.
SUPPORTED_COMPATIBILITY_SOURCES = frozenset({"freizeitkarte", "opentopomap", "maprando", "bbbike", "osmapa", "luckymaps", "openfietsmap", "tmz", "custom"})
ALLOWED_KEYS = {
    "operationKind", "oldMapPreserved",
    "failureContext", "originalFailureContext", "inventoryMetrics",
    "garminModelDescription", "garminModelPartNumber",
    "schemaVersion", "id", "timestamp", "model", "compatibilityIdentity", "variant", "caseSizeMm", "displayType", "canonicalDeviceId", "family", "firmwareVersion",
    "usbVendorID", "usbProductID", "transport", "provider", "region",
    "mapRelease", "terentoVersion", "macOSVersion", "phaseOutcome",
    "automaticFinishingResult", "reconnectVerified", "mapVisibleAfterReconnect",
    "errorCategory", "userConfirmed", "deletionToken",
    "operationId", "mapResultIndex", "selectedMapCount", "appBuild", "releaseLabel",
    "failureStage", "failureCode", "nativeFailureCode", "writeStarted",
    "remoteObjectCreated", "cleanupAttempted", "cleanupSucceeded",
    "transferProgressBucket", "rawMTPModel", "identityResolutionCode",
    "optionalComponentSelected", "optionalComponentOutcome", "optionalComponentFailureStage",
    "optionalComponentFailureCode", "optionalComponentNativeFailureCode",
}
FORBIDDEN_KEY_PARTS = ("serial", "unitid", "unit_id", "path", "manifest", "username", "token", "password")


class EvidenceValidationError(ValueError):
    pass


# Optional pre-/post-write inventory timing (diagnostics only, never counts).
INVENTORY_METRIC_SCOPES = ("FULL", "GARMIN")
INVENTORY_OBJECT_COUNT_MAX = 10_000_000
INVENTORY_DURATION_MS_MAX = 86_400_000
INVENTORY_METRIC_KEYS = {
    "scope", "prewriteObjectCount", "prewriteDurationMs", "postwriteObjectCount", "postwriteDurationMs",
}


def validate_inventory_metrics(value: Any) -> dict[str, Any]:
    """Return the closed inventoryMetrics object or raise ``EvidenceValidationError``."""
    if not isinstance(value, dict) or set(value) - INVENTORY_METRIC_KEYS:
        raise EvidenceValidationError("invalid_inventory_metrics")
    value = {key: item for key, item in value.items() if item is not None}
    if not {"scope", "prewriteObjectCount", "prewriteDurationMs"} <= set(value):
        raise EvidenceValidationError("invalid_inventory_metrics")
    if value["scope"] not in INVENTORY_METRIC_SCOPES:
        raise EvidenceValidationError("invalid_inventory_metrics")
    for key, maximum in (
        ("prewriteObjectCount", INVENTORY_OBJECT_COUNT_MAX), ("prewriteDurationMs", INVENTORY_DURATION_MS_MAX),
        ("postwriteObjectCount", INVENTORY_OBJECT_COUNT_MAX), ("postwriteDurationMs", INVENTORY_DURATION_MS_MAX),
    ):
        if key in value and (type(value[key]) is not int or not 0 <= value[key] <= maximum):
            raise EvidenceValidationError("invalid_inventory_metrics")
    return value


POSTGRES_INTEGER_MAX = 2_147_483_647
UUID_TEXT = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
FAILURE_STAGES = frozenset({"download", "extract", "source-validation", "preflight", "write", "verify", "cleanup", "manifest"})


def _is_uuid_text(value: Any) -> bool:
    """A 36-character UUID string that PostgreSQL's uuid type accepts."""
    if not isinstance(value, str) or not UUID_TEXT.fullmatch(value):
        return False
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def _validate_storable_fields(event: dict[str, Any]) -> None:
    """Reject values the typed evidence columns cannot store, for every schema.

    Versions 1-2 do not validate diagnostic semantics, but a value that the
    database would refuse is a client error (400), not a retryable 503.
    """
    if "operationId" in event and event["operationId"] is not None and not _is_uuid_text(event["operationId"]):
        raise EvidenceValidationError("invalid_operation_id")
    for key, minimum in (("mapResultIndex", 0), ("selectedMapCount", 1)):
        value = event.get(key)
        if value is not None and (
            type(value) is not int or not minimum <= value <= POSTGRES_INTEGER_MAX
        ):
            raise EvidenceValidationError(f"invalid_{key}")
    for key in ("writeStarted", "remoteObjectCreated", "cleanupAttempted", "cleanupSucceeded",
                "optionalComponentSelected"):
        if event.get(key) is not None and not isinstance(event[key], bool):
            raise EvidenceValidationError(f"invalid_{key}")
    if event.get("transferProgressBucket") not in {None, "0", "1-24", "25-99", "100"}:
        raise EvidenceValidationError("invalid_transfer_progress_bucket")
    for key in ("failureStage", "optionalComponentFailureStage"):
        if event.get(key) not in FAILURE_STAGES | {None}:
            raise EvidenceValidationError(f"invalid_{key}")
    if event.get("optionalComponentOutcome") not in {None, "VERIFIED", "FAILED", "NOT_STARTED", "UNKNOWN"}:
        raise EvidenceValidationError("invalid_optional_component_outcome")
    if event.get("identityResolutionCode") not in {None, "MTP_SERIAL", "GARMIN_UNIT_ID", "UNAVAILABLE"}:
        raise EvidenceValidationError("invalid_identity_resolution_code")
    for key in ("appBuild", "releaseLabel", "failureCode", "nativeFailureCode"):
        value = event.get(key)
        if value is not None and not isinstance(value, str):
            raise EvidenceValidationError(f"invalid_{key}")


def validate_event(raw: bytes) -> dict[str, Any]:
    if not raw or len(raw) > MAX_EVENT_BYTES:
        raise EvidenceValidationError("payload_size")
    try:
        event = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EvidenceValidationError("invalid_json") from exc
    if not isinstance(event, dict) or set(event) - ALLOWED_KEYS:
        raise EvidenceValidationError("unknown_fields")
    if any(
        part in key.lower()
        for key in event
        if key != "deletionToken"
        for part in FORBIDDEN_KEY_PARTS
    ):
        raise EvidenceValidationError("forbidden_field")
    schema_version = event.get("schemaVersion")
    if not isinstance(schema_version, int) or isinstance(schema_version, bool):
        raise EvidenceValidationError("unsupported_schema")
    if schema_version not in {1, 2, 3, 4}:
        raise EvidenceValidationError("unsupported_schema")
    required = {
        "schemaVersion", "id", "timestamp", "model", "usbVendorID", "usbProductID",
        "transport", "provider", "region", "mapRelease", "terentoVersion",
        "macOSVersion", "phaseOutcome", "automaticFinishingResult",
    }
    if schema_version in {1, 2, 3}:
        required.add("deletionToken")
    if required - set(event):
        raise EvidenceValidationError("missing_fields")
    if not _is_uuid_text(event["id"]):
        raise EvidenceValidationError("invalid_event_id")
    for key in ("model", "transport", "provider", "region", "mapRelease", "terentoVersion", "macOSVersion"):
        if not isinstance(event[key], str) or not event[key].strip() or len(event[key]) > 160:
            raise EvidenceValidationError(f"invalid_{key}")
        if "/Users/" in event[key] or "file://" in event[key]:
            raise EvidenceValidationError("local_path")
    allowed_outcomes = {"SUCCEEDED", "FAILED", "NOT_STARTED"} if schema_version in {3, 4} else {"SUCCEEDED", "FAILED"}
    if event["phaseOutcome"] not in allowed_outcomes:
        raise EvidenceValidationError("invalid_outcome")
    if event["automaticFinishingResult"] not in {"VERIFIED", "FAILED", "NOT_REACHED"}:
        raise EvidenceValidationError("invalid_finishing_result")
    if event["phaseOutcome"] == "SUCCEEDED" and event["automaticFinishingResult"] != "VERIFIED":
        raise EvidenceValidationError("inconsistent_success")
    if event["phaseOutcome"] == "FAILED" and event["automaticFinishingResult"] == "VERIFIED":
        raise EvidenceValidationError("inconsistent_failure")
    if event["phaseOutcome"] == "NOT_STARTED" and event["automaticFinishingResult"] != "NOT_REACHED":
        raise EvidenceValidationError("inconsistent_not_started")
    if event.get("errorCategory") not in {
        None, "acquisition", "transport", "verification", "storage",
        "deviceDisconnected", "sourceValidation", "unknown",
    }:
        raise EvidenceValidationError("invalid_error_category")
    for key in ("usbVendorID", "usbProductID"):
        if not isinstance(event[key], int) or isinstance(event[key], bool) or not 0 <= event[key] <= 65535:
            raise EvidenceValidationError(f"invalid_{key}")
    try:
        timestamp = datetime.fromisoformat(str(event["timestamp"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise EvidenceValidationError("invalid_timestamp") from exc
    # Every shipped app encodes this Date with an explicit UTC offset.
    if timestamp.tzinfo is None or timestamp < EARLIEST_EVENT_TIME:
        raise EvidenceValidationError("invalid_timestamp")
    for key in ("compatibilityIdentity", "variant", "displayType", "family", "firmwareVersion"):
        value = event.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > 160 or "/Users/" in value or "file://" in value):
            raise EvidenceValidationError(f"invalid_{key}")
    description = event.get("garminModelDescription")
    if description is not None and (
        not isinstance(description, str) or not description.strip()
        or len(description) > 160 or "/Users/" in description or "file://" in description
        or any(ord(c) < 32 or ord(c) == 127 for c in description)
    ):
        raise EvidenceValidationError("invalid_garminModelDescription")
    part = event.get("garminModelPartNumber")
    if part is not None and (not isinstance(part, str) or re.fullmatch(r"[A-Za-z0-9-]{1,64}", part) is None):
        raise EvidenceValidationError("invalid_garminModelPartNumber")
    raw_mtp_model = event.get("rawMTPModel")
    if raw_mtp_model is not None and (
        not isinstance(raw_mtp_model, str)
        or not raw_mtp_model.strip()
        or len(raw_mtp_model) > 160
        or "/Users/" in raw_mtp_model
        or "file://" in raw_mtp_model
        or any(ord(character) < 32 for character in raw_mtp_model)
    ):
        raise EvidenceValidationError("invalid_rawMTPModel")
    compatibility_identity = str(event.get("compatibilityIdentity") or event["model"]).strip()
    if not compatibility_identity:
        raise EvidenceValidationError("invalid_compatibilityIdentity")
    if event.get("caseSizeMm") is not None and (
        not isinstance(event["caseSizeMm"], int)
        or isinstance(event["caseSizeMm"], bool)
        or not 1 <= event["caseSizeMm"] <= 999
    ):
        raise EvidenceValidationError("invalid_caseSizeMm")
    canonical_device_id = event.get("canonicalDeviceId")
    if canonical_device_id is not None and (
        not isinstance(canonical_device_id, str)
        or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,159}", canonical_device_id) is None
    ):
        raise EvidenceValidationError("invalid_canonicalDeviceId")
    for key in ("reconnectVerified", "mapVisibleAfterReconnect"):
        if key in event and not isinstance(event[key], bool):
            raise EvidenceValidationError(f"invalid_{key}")
    if event.get("reconnectVerified") and (
        event["phaseOutcome"] != "SUCCEEDED"
        or event["automaticFinishingResult"] != "VERIFIED"
    ):
        raise EvidenceValidationError("inconsistent_reconnect_evidence")
    if event.get("mapVisibleAfterReconnect") and not event.get("reconnectVerified"):
        raise EvidenceValidationError("inconsistent_reconnect_evidence")
    provider = event["provider"].lower()
    if provider not in SUPPORTED_COMPATIBILITY_SOURCES:
        raise EvidenceValidationError("unsupported_provider")
    if provider == "custom" and (
        event["region"] != "custom" or event["mapRelease"] != "custom"
    ):
        raise EvidenceValidationError("invalid_custom_identity")
    if event.get("operationKind") not in (None, "update"):
        raise EvidenceValidationError("invalid_operation_kind")
    if event.get("operationKind") == "update":
        if schema_version != 4 or type(event.get("oldMapPreserved")) is not bool:
            raise EvidenceValidationError("invalid_update_evidence")
    elif "oldMapPreserved" in event:
        raise EvidenceValidationError("unexpected_update_fact")
    event["provider"] = provider
    if "userConfirmed" in event and not isinstance(event["userConfirmed"], bool):
        raise EvidenceValidationError("invalid_confirmation")
    if schema_version in {1, 2, 3}:
        if not re.fullmatch(r"[0-9a-fA-F]{64}", str(event["deletionToken"])):
            raise EvidenceValidationError("invalid_deletion_token")
    elif "deletionToken" in event:
        raise EvidenceValidationError("deletion_not_supported")
    if schema_version in {3, 4}:
        _validate_v3(event)
    if event.get("inventoryMetrics") is not None:
        if schema_version != 4:
            raise EvidenceValidationError("invalid_inventory_metrics")
        event["inventoryMetrics"] = validate_inventory_metrics(event["inventoryMetrics"])
    else:
        event.pop("inventoryMetrics", None)
    _validate_storable_fields(event)
    try:
        validate_event_contexts(event)
    except ValueError as exc:
        raise EvidenceValidationError(str(exc)) from exc
    return event


def _validate_v3(event: dict[str, Any]) -> None:
    required = {
        "operationId", "mapResultIndex", "selectedMapCount", "appBuild", "releaseLabel",
        "writeStarted", "remoteObjectCreated", "cleanupAttempted", "cleanupSucceeded",
        "transferProgressBucket",
    }
    if event.get("operationKind") == "update":
        required.discard("transferProgressBucket")
    if required - set(event):
        raise EvidenceValidationError("missing_diagnostic_fields")
    if not _is_uuid_text(event["operationId"]):
        raise EvidenceValidationError("invalid_operation_id")
    if not isinstance(event["mapResultIndex"], int) or isinstance(event["mapResultIndex"], bool):
        raise EvidenceValidationError("invalid_map_result_index")
    if not isinstance(event["selectedMapCount"], int) or isinstance(event["selectedMapCount"], bool):
        raise EvidenceValidationError("invalid_selected_map_count")
    if not 0 <= event["mapResultIndex"] < event["selectedMapCount"] <= 100:
        raise EvidenceValidationError("invalid_map_result_position")
    for key in ("appBuild", "releaseLabel"):
        if (
            not isinstance(event[key], str)
            or not event[key].strip()
            or len(event[key]) > 80
            or "/Users/" in event[key]
            or "file://" in event[key]
        ):
            raise EvidenceValidationError(f"invalid_{key}")
    try:
        event["releaseLabel"] = validate_release_label(event["releaseLabel"])
    except ValueError as exc:
        raise EvidenceValidationError("invalid_releaseLabel") from exc
    for key in ("writeStarted", "remoteObjectCreated", "cleanupAttempted", "cleanupSucceeded"):
        if not isinstance(event[key], bool):
            raise EvidenceValidationError(f"invalid_{key}")
    if "transferProgressBucket" in event and event["transferProgressBucket"] not in {"0", "1-24", "25-99", "100"}:
        raise EvidenceValidationError("invalid_transfer_progress_bucket")
    stages = {"download", "extract", "source-validation", "preflight", "write", "verify", "cleanup", "manifest"}
    if event.get("failureStage") not in stages | {None}:
        raise EvidenceValidationError("invalid_failure_stage")
    failure_codes = {
        "INSTALL_BLOCKED_EXISTING_MAP_CONFLICT", "INSTALL_BLOCKED_SOURCE_ARTIFACT_INVALID",
        "INSTALL_BLOCKED_INSUFFICIENT_SPACE", "INSTALL_BLOCKED_UNKNOWN_INSTALL_SIZE",
        "INSTALL_BLOCKED_UNKNOWN_TARGET", "INSTALL_BLOCKED_MAP_IDENTITY_AMBIGUOUS",
        "INSTALL_BLOCKED_BACKUP_FAILED", "INSTALL_BLOCKED_DOWNLOAD_FAILED",
        "INSTALL_BLOCKED_SOURCE_VALIDATION_FAILED", "INSTALL_FAILED_DEVICE_DISCONNECTED",
        "INSTALL_FAILED_PREFLIGHT_MTP_READ",
        "INSTALL_FAILED_WRITE", "INSTALL_FAILED_SIZE_MISMATCH", "INSTALL_FAILED_HASH_MISMATCH",
        "INSTALL_FAILED_REMOTE_FILE_MISSING", "INSTALL_FAILED_METADATA_MISMATCH",
        "INSTALL_FAILED_MANIFEST", "INSTALL_FAILED_PROTECTION_VIOLATION",
        "INSTALL_FAILED_CLEANUP", "INSTALL_BLOCKED_TRANSACTION_ALREADY_RUNNING",
        "INSTALL_FAILED_INVALID_STATE_TRANSITION", "INSTALL_BLOCKED_VERIFICATION_REQUIRED",
        "INSTALL_NOT_STARTED_AFTER_EARLIER_FAILURE",
        "INSTALL_BLOCKED_STABLE_WATCH_IDENTITY_UNAVAILABLE",
        "INSTALL_BLOCKED_TERENTO_DEVICE_SCOPE",
        "INSTALL_AUTHORIZATION_UNAVAILABLE",
        "INSTALL_FAILED_UNKNOWN",
    }
    if event.get("operationKind") == "update":
        failure_codes = {'UPDATE_FAILED_ACQUISITION', 'UPDATE_FAILED_DEVICE_DISCONNECTED', 'UPDATE_BLOCKED_TRANSACTION_ALREADY_RUNNING', 'UPDATE_BLOCKED_TERENTO_DEVICE_SCOPE', 'UPDATE_FAILED_WRITE', 'UPDATE_BLOCKED_UNKNOWN_TARGET', 'UPDATE_FAILED_POST_VERIFY', 'UPDATE_FAILED_HASH_MISMATCH', 'UPDATE_BLOCKED_AMBIGUOUS_MAP_IDENTITY', 'UPDATE_FAILED_SOURCE_VALIDATION', 'UPDATE_BLOCKED_UNSUPPORTED_DEVICE', 'UPDATE_BLOCKED_NO_UPDATE', 'UPDATE_FAILED_COMMIT', 'UPDATE_FAILED_SIZE_MISMATCH', 'UPDATE_BLOCKED_NEWER_INSTALLED', 'UPDATE_BLOCKED_CONFIRMATION_REQUIRED', 'UPDATE_BLOCKED_INSUFFICIENT_SPACE', 'UPDATE_FAILED_REMOTE_MISSING', 'UPDATE_BLOCKED_NOT_MANAGED', 'UPDATE_FAILED_MANIFEST_RECONCILIATION', 'UPDATE_BLOCKED_UNKNOWN_STATE', 'UPDATE_FAILED_METADATA_MISMATCH', 'UPDATE_FAILED_CLEANUP', 'UPDATE_BLOCKED_CURRENT_OBJECT_CHANGED'}
    if event.get("failureCode") not in failure_codes | {None}:
        raise EvidenceValidationError("invalid_failure_code")
    native_codes = {
        "TARGET_ALREADY_EXISTS", "REMOTE_FILE_MISSING", "OBJECT_ID_MISMATCH",
        "UNSUPPORTED_DEVICE", "DEVICE_DISCONNECTED", "SEND_OBJECT_FAILED",
        "READBACK_FAILED", "DELETE_FAILED", "MTP_OPEN_FAILED", "GARMIN_ROOT_COUNT_INVALID",
        "PREFLIGHT_MTP_READ_FAILED", "LIVE_IDENTITY_MISMATCH",
        "STABLE_WATCH_IDENTITY_UNAVAILABLE", "GARMIN_DEVICE_XML_INVALID",
    }
    if event.get("nativeFailureCode") not in native_codes | {None}:
        raise EvidenceValidationError("invalid_native_failure_code")
    optional_selected = event.get("optionalComponentSelected")
    if optional_selected is not None and not isinstance(optional_selected, bool):
        raise EvidenceValidationError("invalid_optional_component_selection")
    optional_outcome = event.get("optionalComponentOutcome")
    optional_fields = (
        "optionalComponentOutcome", "optionalComponentFailureStage",
        "optionalComponentFailureCode", "optionalComponentNativeFailureCode",
    )
    if optional_selected is False and any(event.get(key) is not None for key in optional_fields):
        raise EvidenceValidationError("inconsistent_optional_component")
    if optional_selected is not True and any(event.get(key) is not None for key in optional_fields):
        raise EvidenceValidationError("missing_optional_component_selection")
    if optional_outcome not in {None, "VERIFIED", "FAILED", "NOT_STARTED", "UNKNOWN"}:
        raise EvidenceValidationError("invalid_optional_component_outcome")
    if optional_outcome == "VERIFIED" and any(
        event.get(key) is not None
        for key in ("optionalComponentFailureStage", "optionalComponentFailureCode", "optionalComponentNativeFailureCode")
    ):
        raise EvidenceValidationError("inconsistent_optional_component_success")
    optional_stages = {"download", "extract", "source-validation", "preflight", "write", "verify", "cleanup", "manifest"}
    if event.get("optionalComponentFailureStage") not in optional_stages | {None}:
        raise EvidenceValidationError("invalid_optional_component_stage")
    if event.get("optionalComponentFailureCode") not in failure_codes | {None}:
        raise EvidenceValidationError("invalid_optional_component_failure_code")
    if event.get("optionalComponentNativeFailureCode") not in native_codes | {None}:
        raise EvidenceValidationError("invalid_optional_component_native_failure_code")
    if event.get("identityResolutionCode") not in {
        None, "MTP_SERIAL", "GARMIN_UNIT_ID", "UNAVAILABLE"
    }:
        raise EvidenceValidationError("invalid_identity_resolution_code")
    if event["phaseOutcome"] == "SUCCEEDED" and any(event.get(key) is not None for key in ("failureStage", "failureCode", "nativeFailureCode")):
        raise EvidenceValidationError("inconsistent_success_diagnostics")
    if event["phaseOutcome"] in {"FAILED", "NOT_STARTED"} and (
        event.get("failureStage") is None or event.get("failureCode") is None
    ):
        raise EvidenceValidationError("missing_failure_diagnostics")
    if event["phaseOutcome"] == "NOT_STARTED" and event["writeStarted"]:
        raise EvidenceValidationError("inconsistent_not_started")
    if event["remoteObjectCreated"] and not event["writeStarted"]:
        raise EvidenceValidationError("inconsistent_remote_object")
    if event["cleanupSucceeded"] and not event["cleanupAttempted"]:
        raise EvidenceValidationError("inconsistent_cleanup")
