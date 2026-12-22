from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit


KINDS = {"WEEKLY_TEST", "RELEASE_GATE", "DEPLOYMENT", "INDEXNOW"}
COMPONENTS = {"test-matrix", "release", "site", "catalog-api", "indexnow"}
STATUSES = {"HEALTHY", "WARNING", "FAILED", "UNKNOWN"}
IDENTIFIER = re.compile(r"[A-Za-z0-9._:-]{1,160}")
COMMIT_SHA = re.compile(r"[0-9a-f]{40}")
SEMVER = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?")
INDEXNOW_RESULTS = {
    "submitted",
    "validation_pending",
    "no_changes",
    "pending_retry",
    "action_required",
    "not_initialized",
    "bootstrap",
    "live_verification_failed",
    "partial_success",
}
INDEXNOW_ERROR_CODES = {
    "validation_pending",
    "missing_configuration",
    "live_verification_failed",
    "key_verification_failed",
    "http_400",
    "http_403",
    "http_422",
    "http_429",
    "http_5xx",
    "network_timeout",
    "pending_retry",
    "report_delivery_failed",
}
INDEXNOW_DETAIL_KEYS = {
    "publication_id",
    "result",
    "last_submission_at",
    "last_successful_submission_at",
    "attempted_url_count",
    "http_200_count",
    "http_202_count",
    "http_status",
    "pending_url_count",
    "oldest_pending_at",
    "error_code",
    "error_summary",
    "url_preview",
    "url_preview_count",
    "url_preview_total",
}
PUBLIC_URL_HOST = "terento.app"


class OperationalObservationError(ValueError):
    pass


# Provider check codes (provider_health.py) in plain words. The code itself
# stays in the check details.
_CHECK_REASONS = {
    "website_unreachable": "The website did not answer",
    "website_redirect_host": "The website redirects to another address",
    "catalog_unreachable": "The map list did not answer",
    "catalog_redirect_host": "The map list redirects to another address",
    "catalog_http": "The map list returned an error",
    "catalog_body_empty": "The map list is empty",
    "catalog_not_evaluated": "The map list was not checked",
    "rate_limited": "The provider asked to wait",
    "download_unreachable": "The download server did not answer",
    "download_redirect_host": "A download redirects to another address",
    "download_mime": "A download has the wrong file type",
    "download_magic": "A download is not a valid archive",
    "download_not_evaluated": "No download was checked",
    "img_missing": "A download has no map file",
    "package_check": "One package failed its check",
}
_CHECK_CODE = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+(?::\w+)?|[A-Z][A-Za-z]*(?:Error|Exception|Timeout)")


def plain_check_reason(value: Any) -> str:
    """Check codes as text; a message that is already text stays as it is."""
    text = str(value or "").strip()
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if not parts or not all(_CHECK_CODE.fullmatch(part) for part in parts):
        return text
    reasons: list[str] = []
    for part in parts:
        code = part.split(":", 1)[0]
        status = re.fullmatch(r"(download|package)_http_(\d{3})", code)
        reason = (
            f"A download returned HTTP {status[2]}" if status
            else _CHECK_REASONS.get(code, "Check failed")
        )
        if reason not in reasons:
            reasons.append(reason)
    return "; ".join(reasons)


def provider_catalog_health(
    provider: dict[str, Any], *, now: datetime | None = None,
) -> dict[str, str]:
    """Reduce provider collection and source evidence to one actionable state."""

    current = now or datetime.now(timezone.utc)
    name = str(provider.get("name") or provider.get("id") or "Provider")
    collection_status = str(provider.get("lastCollectionStatus") or "UNKNOWN").upper()
    provider_health = str(provider.get("health") or "UNKNOWN").upper()
    success_at = _optional_timestamp(
        provider.get("lastCollectionSuccess") or provider.get("lastCatalogSync")
    )
    code = str(
        provider.get("lastCollectionErrorDetail")
        or provider.get("lastCollectionErrorCode")
        or provider.get("lastHealthError")
        or ""
    ).strip()
    error = plain_check_reason(code)
    technical = {"code": code} if code and code != error else {}

    if collection_status == "FAILED":
        return {
            "status": "FAILED",
            "reason": error or f"The latest {name} catalog collection failed.",
            **technical,
            "action": "Open the provider collection run, correct the source error, and retry collection.",
        }
    if success_at is None:
        return {
            "status": "UNKNOWN",
            "reason": f"No successful {name} catalog collection has been recorded.",
            "action": "Run the provider collector and verify that a successful snapshot is retained.",
        }
    if current - success_at > timedelta(days=2):
        return {
            "status": "WARNING",
            "reason": f"The latest successful {name} catalog collection is more than 2 days old.",
            "action": "Check the daily scheduler and run this provider collection again.",
        }
    lifecycle_status = str(provider.get("status") or "ACTIVE").upper()
    if lifecycle_status != "ACTIVE":
        return {
            "status": "WARNING",
            "reason": f"The {name} provider lifecycle state is {lifecycle_status.title()}, not Active.",
            "action": "Review the provider activation gate before enabling downloads or updates.",
        }
    if provider_health == "DOWN":
        return {
            "status": "FAILED",
            "reason": error or f"The latest {name} source health check reports DOWN.",
            **technical,
            "action": "Inspect the provider health check before offering new downloads or updates.",
        }
    if provider_health in {"DEGRADED", "UNKNOWN"}:
        return {
            "status": "WARNING",
            "reason": error or f"The latest {name} source health is {provider_health.title()}.",
            **technical,
            "action": "Run the provider health check and review its source diagnostics.",
        }
    if not str(provider.get("latestRelease") or "").strip():
        return {
            "status": "WARNING",
            "reason": f"The {name} snapshot has no retained latest-release label.",
            "action": "Run the updated collector once to establish release evidence.",
        }
    return {
        "status": "HEALTHY",
        "reason": f"The latest {name} catalog collection and source health are current.",
        "action": "No action required.",
    }


def validate_observation(document: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "schemaVersion", "observationId", "kind", "component", "status",
        "observedAt", "sourceRunId", "sourceRunUrl", "commitSha",
        "releaseVersion", "buildNumber", "summary", "details",
    }
    if set(document) - allowed or document.get("schemaVersion") != 1:
        raise OperationalObservationError("invalid_observation_contract")

    observation_id = _identifier(document.get("observationId"), "observation_id")
    source_run_id = _identifier(document.get("sourceRunId"), "source_run_id")
    kind = str(document.get("kind") or "").strip().upper()
    component = str(document.get("component") or "").strip().lower()
    status = str(document.get("status") or "").strip().upper()
    if kind not in KINDS or component not in COMPONENTS or status not in STATUSES:
        raise OperationalObservationError("invalid_observation_classification")

    commit_sha = str(document.get("commitSha") or "").strip().lower()
    if not COMMIT_SHA.fullmatch(commit_sha):
        raise OperationalObservationError("invalid_commit_sha")

    run_url = str(document.get("sourceRunUrl") or "").strip()
    parsed_url = urlsplit(run_url)
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname != "github.com"
        or not parsed_url.path.startswith("/VooZ2/terento/actions/runs/")
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise OperationalObservationError("invalid_source_run_url")

    observed_at = _timestamp(document.get("observedAt"))
    release_version = _optional_text(document.get("releaseVersion"), 80)
    if release_version and not SEMVER.fullmatch(release_version):
        raise OperationalObservationError("invalid_release_version")
    build_number = _optional_text(document.get("buildNumber"), 40)
    if build_number and not build_number.isdigit():
        raise OperationalObservationError("invalid_build_number")
    summary = _optional_text(document.get("summary"), 1_000)
    details = document.get("details") or {}
    if not isinstance(details, dict) or len(details) > 32:
        raise OperationalObservationError("invalid_details")
    normalized_details: dict[str, str | int | float | bool | None] = {}
    for key, value in details.items():
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", key):
            raise OperationalObservationError("invalid_detail_key")
        if not isinstance(value, (str, int, float, bool, type(None))):
            raise OperationalObservationError("invalid_detail_value")
        if isinstance(value, str) and len(value) > 500:
            raise OperationalObservationError("invalid_detail_value")
        normalized_details[key] = value
    if kind != "INDEXNOW" and component == "indexnow":
        raise OperationalObservationError("invalid_observation_classification")
    if kind == "INDEXNOW" and component != "indexnow":
        raise OperationalObservationError("invalid_observation_classification")
    if kind == "INDEXNOW":
        normalized_details = _validate_indexnow_details(normalized_details)

    # Keep storage bounded independently from the HTTP body limit.
    if len(json.dumps(normalized_details, separators=(",", ":"))) > 8_000:
        raise OperationalObservationError("invalid_details")

    return {
        "observation_id": observation_id,
        "kind": kind,
        "component": component,
        "status": status,
        "observed_at": observed_at,
        "source_run_id": source_run_id,
        "source_run_url": run_url,
        "commit_sha": commit_sha,
        "release_version": release_version,
        "build_number": build_number,
        "summary": summary,
        "details": normalized_details,
    }


def _identifier(value: Any, field: str) -> str:
    candidate = str(value or "").strip()
    if not IDENTIFIER.fullmatch(candidate):
        raise OperationalObservationError(f"invalid_{field}")
    return candidate


def _timestamp(value: Any) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (ValueError, TypeError):
        raise OperationalObservationError("invalid_observed_at") from None
    if parsed.tzinfo is None:
        raise OperationalObservationError("invalid_observed_at")
    normalized = parsed.astimezone(timezone.utc)
    if abs((datetime.now(timezone.utc) - normalized).total_seconds()) > 7 * 86400:
        raise OperationalObservationError("observed_at_out_of_range")
    return normalized


def _optional_timestamp(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _optional_text(value: Any, maximum: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise OperationalObservationError("invalid_text_value")
    candidate = value.strip()
    if not candidate:
        return None
    if len(candidate) > maximum or any(ord(character) < 32 and character not in "\n\t" for character in candidate):
        raise OperationalObservationError("invalid_text_value")
    return candidate


def _validate_indexnow_details(details: dict[str, str | int | float | bool | None]) -> dict[str, str | int | float | bool | None]:
    """Validate the deliberately small, secret-free IndexNow report shape."""

    if set(details) - INDEXNOW_DETAIL_KEYS:
        raise OperationalObservationError("invalid_indexnow_details")

    publication_id = details.get("publication_id")
    if not isinstance(publication_id, str) or not IDENTIFIER.fullmatch(publication_id):
        raise OperationalObservationError("invalid_indexnow_publication_id")

    result = details.get("result")
    if not isinstance(result, str) or result not in INDEXNOW_RESULTS:
        raise OperationalObservationError("invalid_indexnow_result")

    for field in ("last_submission_at", "last_successful_submission_at", "oldest_pending_at"):
        value = details.get(field)
        if value is not None:
            if not isinstance(value, str) or _parse_report_timestamp(value) is None:
                raise OperationalObservationError("invalid_indexnow_timestamp")

    for field in ("attempted_url_count", "http_200_count", "http_202_count", "pending_url_count", "http_status", "url_preview_count", "url_preview_total"):
        value = details.get(field)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise OperationalObservationError("invalid_indexnow_count")
    status = details.get("http_status")
    if status is not None and not 100 <= status <= 599:
        raise OperationalObservationError("invalid_indexnow_http_status")
    http_200_count = details.get("http_200_count")
    http_202_count = details.get("http_202_count")
    if result == "submitted" and (status != 200 or not isinstance(http_200_count, int) or http_200_count <= 0):
        raise OperationalObservationError("invalid_indexnow_result_evidence")
    if result == "validation_pending" and (status != 202 or not isinstance(http_202_count, int) or http_202_count <= 0):
        raise OperationalObservationError("invalid_indexnow_result_evidence")
    if status not in {None, 200, 202} and any(
        details.get(field, 0) not in {None, 0}
        for field in ("http_200_count", "http_202_count")
    ):
        raise OperationalObservationError("invalid_indexnow_result_evidence")

    error_code = details.get("error_code")
    if error_code is not None and (not isinstance(error_code, str) or error_code not in INDEXNOW_ERROR_CODES):
        raise OperationalObservationError("invalid_indexnow_error_code")
    error_summary = details.get("error_summary")
    if error_summary is not None:
        if not isinstance(error_summary, str) or error_summary not in {
            "IndexNow configuration is missing.",
            "The public IndexNow key check failed.",
            "Live public-site verification failed before notification.",
            "IndexNow validation is still pending.",
            "IndexNow returned a permanent request error.",
            "IndexNow is temporarily unavailable; pending URLs will be retried.",
            "The IndexNow submission was only partially accepted.",
            "The operational report could not be delivered after retries.",
        }:
            raise OperationalObservationError("invalid_indexnow_error_summary")

    preview = details.get("url_preview")
    preview_urls = []
    if preview is not None:
        if not isinstance(preview, str) or len(preview) > 2_000:
            raise OperationalObservationError("invalid_indexnow_url_preview")
        preview_urls = [line for line in preview.split("\n") if line]
        if len(preview_urls) > 10 or any(not _is_public_url(url) for url in preview_urls):
            raise OperationalObservationError("invalid_indexnow_url_preview")
    preview_count = details.get("url_preview_count")
    preview_total = details.get("url_preview_total")
    if preview_count is not None and preview_count != len(preview_urls):
        raise OperationalObservationError("invalid_indexnow_url_preview")
    if preview_total is not None and preview_total < len(preview_urls):
        raise OperationalObservationError("invalid_indexnow_url_preview")
    if preview_total is not None and preview_count is None:
        raise OperationalObservationError("invalid_indexnow_url_preview")
    if preview_total is not None and preview_total > 10_000:
        raise OperationalObservationError("invalid_indexnow_url_preview")

    return details


def _parse_report_timestamp(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _is_public_url(value: str) -> bool:
    parsed = urlsplit(value)
    return (
        parsed.scheme == "https"
        and parsed.netloc == PUBLIC_URL_HOST
        and parsed.path.startswith("/")
        and (parsed.path == "/" or parsed.path.endswith("/"))
        and not parsed.query
        and not parsed.fragment
    )
