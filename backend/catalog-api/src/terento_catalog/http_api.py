from __future__ import annotations

import hashlib
import json
from pathlib import Path
import logging
import hmac
import re
import secrets
import threading
import time
import unicodedata
from collections import defaultdict, deque
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlsplit
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .admin_agent_view import AGENT_SESSION, agent_page, page_view
from .admin_attention import attention_report
from .admin_region_countries import region_country_scope
from .admin_revisions import statistics_revisions
from .admin import (
    ADMIN_STYLES,
    ADMIN_STYLESHEET_PATH,
    WORLD_MAP_SCRIPT,
    WORLD_MAP_SCRIPT_PATH,
    AdminValidationError,
    account_page,
    dashboard_page,
    device_detail_page,
    device_identification_page,
    diagnostics_page,
    PLANNED_FIXES_PATH,
    github_issue_queue_page,
    identity_review_page,
    admin_error_page,
    _ADMIN_NONCE_PLACEHOLDER,
    missing_reports_page,
    devices_page,
    map_statistics_page,
    local_test_data_page,
    first_run_page,
    overview_page,
    provider_detail_page,
    providers_page,
    _admin_device_payload,
    _admin_map_display_name,
    _admin_region_display_name,
    _admin_region_identity,
    _map_statistics_summary,
    _normalise_github_issue_reference,
    hash_password,
    login_page,
    new_token,
    setup_page,
    system_health_page,
    token_hash,
    UNKNOWN_USER_PASSWORD_HASH,
    validate_password,
    validate_username,
    verify_password,
)
from .asset_storage import AssetStorage
from .asset_attribution import generic_fallback_image, public_asset_source
from .catalog import build_catalog, catalog_etag, serialize_catalog
from .config import DEFAULT_TRUSTED_PROXIES
from .db import (
    APP_DISTRIBUTIONS, Database, IdentityResolutionError, _canonical_map_statistics_summary, _fill_overview_trend_buckets,
    _next_overview_bucket, _overview_bucket_floor,
    combine_trend_rows, web_installer_identity,
)
from .device_catalog import (
    CONTROLLED_ASSET_PREFIX,
    _official_source_image_url,
    build_device_catalog,
    device_catalog_etag,
    serialize_device_catalog,
)
from .installation_problems import PLANNED_VERSION_PATTERN
from .installation_policy import (
    build_installation_policy,
    installation_policy_etag,
    serialize_installation_policy,
)
from .compatibility_evidence import (
    EvidenceValidationError,
    validate_event,
)
from .compatibility_status import calculate_compatibility_status
from .collect import collect_provider_once
from .admin_web_installer import web_installer_csv, web_installer_page
from .admin_visits_map import VISITS_MAP_SVG
from .admin_website_stats import VISITS_MAP_PATH, app_store_blocks, search_console_blocks, website_stats_blocks, website_stats_page
from . import asc_stats
from .umami_stats import UmamiStats
from .gsc_stats import DEFAULT_PERIOD as GSC_DEFAULT_PERIOD, PERIODS as GSC_PERIODS, GscStats
from .web_installer import (
    MAX_WEB_INSTALLER_BYTES,
    WebInstallerValidationError,
    chart_summary as web_installer_chart_summary,
    summarize as summarize_web_installer,
    validate_event as validate_web_installer_event,
    validate_relay_job,
)
from .app_funnel import (
    FUNNEL_MEASUREMENT_FIELDS,
    FUNNEL_OUTCOMES,
    MAX_FUNNEL_EVENT_BYTES,
    FunnelValidationError,
    release_version_order,
    validate_funnel_event,
)
from .support_reports import (
    MAX_SUPPORT_REPORT_BYTES,
    SupportReportValidationError,
    normalise_admin_note,
    normalise_reference,
    validate_support_report,
)
from .map_events import (
    MapEventValidationError,
    validate_map_event,
    validate_statistics_filters,
)
from .operational_health import (
    OperationalObservationError,
    provider_catalog_health,
    validate_observation,
)
from .provider_catalog import (
    KNOWN_PROVIDER_DEFINITIONS,
    FreizeitkarteProviderAdapter,
    OpenTopoMapProviderAdapter,
)
from .provider_health import check_provider as run_provider_health_check
from .statistics_periods import ADMIN_PERIODS, PERIOD_BUCKETS, all_time_bucket, period_start, previous_period

LOGGER = logging.getLogger(__name__)

# Per-client anonymous intake limits (requests per 60 s). One multi-map install
# with optional contours emits about seven map events and one diagnostic per
# map, and a selection may contain up to 100 maps; sequential client uploads
# take tens of milliseconds each. These limits absorb such a burst, plus
# retries and users sharing one NAT address, while still bounding abuse.
MAP_EVENT_RATE_LIMIT = 600
COMPATIBILITY_EVENT_RATE_LIMIT = 300
# A session sends at most one event per (stage, outcome, baseModel).
APP_FUNNEL_EVENT_RATE_LIMIT = 120
# Web installer records come from one installer server, which limits each computer.
WEB_INSTALLER_RATE_LIMIT = 1200
# A user sends a support report only by explicit choice; retries reuse the id.
SUPPORT_REPORT_RATE_LIMIT = 10
SUPPORT_REPORT_DAILY_LIMIT = 30
PUBLIC_ROWS_MAX_LIMIT = 500
SUPPORT_REPORT_DAILY_WINDOW_SECONDS = 86_400
RATE_LIMIT_WINDOW_SECONDS = 60
# Read-only operator agent reads (GET /internal/attention), counted before auth.
ATTENTION_RATE_LIMIT = 12
# Read-only Admin page reads by the same agent (GET /internal/attention?page=).
ATTENTION_PAGE_RATE_LIMIT = 60
# Same-host Admin redirects an agent page read follows (old links, period resets).
ATTENTION_PAGE_REDIRECTS = 3
# The agent's writes (POST /internal/attention): Resolve one installation or
# update diagnostic, or Reopen one the agent itself resolved. Owner decisions
# 2026-11-20 (installation Resolve) and 2026-11-26 (update Resolve, own Reopen).
# 2026-12-22: it also approves or rejects one Model sources link.
ATTENTION_ACTION_RATE_LIMIT = 10
ATTENTION_INSTALLATION_DIAGNOSTIC = r"result:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:(0|[1-9][0-9]{0,3})"
ATTENTION_UPDATE_DIAGNOSTIC = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# action -> (diagnosticId pattern, exact field set)
ATTENTION_ACTIONS = {
    "plan_installation_diagnostic": (ATTENTION_INSTALLATION_DIAGNOSTIC, frozenset({"action", "diagnosticId", "version", "note"})),
    "resolve_installation_diagnostic": (ATTENTION_INSTALLATION_DIAGNOSTIC, frozenset({"action", "diagnosticId", "reason", "note"})),
    "reopen_installation_diagnostic": (ATTENTION_INSTALLATION_DIAGNOSTIC, frozenset({"action", "diagnosticId", "note"})),
    "plan_update_diagnostic": (ATTENTION_UPDATE_DIAGNOSTIC, frozenset({"action", "diagnosticId", "version", "note"})),
    "resolve_update_diagnostic": (ATTENTION_UPDATE_DIAGNOSTIC, frozenset({"action", "diagnosticId", "reason", "note"})),
    "reopen_update_diagnostic": (ATTENTION_UPDATE_DIAGNOSTIC, frozenset({"action", "diagnosticId", "note"})),
}
ATTENTION_MODEL_SOURCE_ACTION = "review_model_source"
ATTENTION_MODEL_SOURCE_FIELDS = frozenset({"action", "mappingId", "status", "note"})
ATTENTION_ACTION_REASONS = frozenset({"NOT_TERENTO_ISSUE", "FIXED"})
ATTENTION_ACTION_NOTE_PREFIX = "Claude agent: "
ATTENTION_ACTION_NOTE_MAX = 500 - len(ATTENTION_ACTION_NOTE_PREFIX)
# Socket timeout for one blocking read or write. A stalled or slow-loris client
# cannot pin a server thread indefinitely; large bodies and responses still
# progress as long as each chunk arrives within this interval.
REQUEST_SOCKET_TIMEOUT_SECONDS = 60
# Idle keys are swept periodically so the in-memory limiter cannot grow without bound.
RATE_LIMIT_SWEEP_INTERVAL = 1000


# Providers a Debug build may name in `?preview=` (v6, v7) to see while they have
# never been ACTIVE. A projection that does not publish a provider ignores it.
CATALOG_PREVIEW_PROVIDERS = frozenset({"luckymaps", "openfietsmap", "tmz"})


def _always_listed_preview_styles() -> frozenset[str]:
    from .map_preview.styles import STYLES

    return frozenset(style.id for style in STYLES if not style.listed_when_enabled)


_ALWAYS_LISTED_PREVIEW_STYLES = _always_listed_preview_styles()
# Dashboard tile values that are compared with the previous period.
_OVERVIEW_COMPARED = ("completedDownloadCount", "completedInstallCount")


def _never_activated(row: dict[str, Any]) -> bool:
    """True for a registered provider that has not been ACTIVE even once."""
    if (row.get("provider_status") or "ACTIVE") == "ACTIVE":
        return False
    return "provider_first_activated_at" in row and row["provider_first_activated_at"] is None


def _catalog_preview(query: str) -> frozenset[str]:
    names = ",".join(parse_qs(query).get("preview", []))
    return frozenset(name.strip().lower() for name in names.split(",")) & CATALOG_PREVIEW_PROVIDERS


def _public_install_counts(row: dict[str, Any]) -> dict[str, Any]:
    """Public install counts: app and web results together, with each part
    (owner decision 2026-10-11). Evidence status and reconnect-verified
    installs stay app-only."""
    app_attempts = int(row.get("attempted_install_count") or 0)
    app_successful = int(row.get("successful_install_count") or 0)
    web_attempts = int(row.get("web_attempted_install_count") or 0)
    web_successful = int(row.get("web_successful_install_count") or 0)
    successful = app_successful + web_successful
    failed = int(row.get("failed_install_count") or 0) + int(row.get("web_failed_install_count") or 0)
    if web_attempts:
        rate = round(successful * 100 / (successful + failed), 1) if successful + failed else None
    else:
        rate = float(row["success_rate"]) if row.get("success_rate") is not None else None
    last = max(
        (value for value in (row.get("last_success"), row.get("web_last_success")) if isinstance(value, datetime)),
        default=row.get("last_success"),
    )
    return {
        "attemptedInstallations": app_attempts + web_attempts,
        "successfulInstallations": successful,
        "appSuccessfulInstallations": app_successful,
        "webSuccessfulInstallations": web_successful,
        "failedInstallations": failed,
        "successRate": rate,
        "lastSuccessfulInstallation": last.isoformat() if isinstance(last, datetime) else last,
    }


def _admin_time_zone(value: Any) -> str:
    candidate = str(value or "UTC").strip()
    if not candidate or len(candidate) > 80:
        return "UTC"
    try:
        ZoneInfo(candidate)
    except (ZoneInfoNotFoundError, ValueError):
        return "UTC"
    return candidate


class ProviderActivationBlocked(ValueError):
    """Raised when a provider has not passed the activation evidence gate."""

    def __init__(self, gate: dict[str, Any]) -> None:
        self.gate = gate
        super().__init__("provider_activation_blocked")


def _funnel_model_key(value: Any) -> str:
    """The app's model normalization: case and diacritics folded, non-alphanumerics as spaces."""
    text = unicodedata.normalize("NFKD", str(value or "")).casefold()
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _funnel_trend(
    rows: list[dict[str, Any]], *, bucket: str, since: datetime | None, until: datetime, time_zone: str,
) -> list[dict[str, Any]]:
    """Sessions per bucket with display-only zero buckets across the period."""
    indexed = {
        _overview_bucket_floor(row["bucket"], bucket, time_zone=time_zone): row
        for row in rows if isinstance(row.get("bucket"), datetime)
    }
    if not indexed:
        return []
    current = _overview_bucket_floor(since, bucket, time_zone=time_zone) if since else min(indexed)
    end = _overview_bucket_floor(until, bucket, time_zone=time_zone)
    trend = []
    while current <= end:
        row = indexed.get(current) or {}
        sessions = int(row.get("sessionCount") or 0)
        connected = int(row.get("connectedSessionCount") or 0)
        trend.append({
            "bucket": current.isoformat(),
            "sessionCount": sessions,
            "connectedSessionCount": connected,
            "neverConnectedSessionCount": sessions - connected,
        })
        current = _overview_bucket_floor(
            _next_overview_bucket(current, bucket, time_zone=time_zone), bucket, time_zone=time_zone,
        )
    return trend


def _funnel_outcome_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Non-zero outcome counts, largest first."""
    return [
        {"outcome": outcome, "sessionCount": count}
        for outcome, count in sorted(
            ((row["outcome"], row["sessionCount"]) for row in rows), key=lambda item: (-item[1], item[0]),
        )
        if count
    ]


# Most values listed per measurement field; only usbProductId is open-ended.
FUNNEL_MEASUREMENT_VALUE_LIMIT = 20


def _funnel_measurements(
    measured: dict[str, dict[str, Any]], counts: dict[tuple[str, str], int],
) -> list[dict[str, Any]]:
    """One entry per measurement field, in contract order: the sessions with
    its outcome, the sessions that reported the field and the non-zero
    sessions per reported value, largest first."""
    result = []
    for field, (stage, outcome, _) in FUNNEL_MEASUREMENT_FIELDS.items():
        row = measured.get(field) or {}
        entry: dict[str, Any] = {
            "field": field,
            "stage": stage,
            "outcome": outcome,
            "outcomeSessionCount": counts.get((stage, outcome), 0),
            "reportedSessionCount": int(row.get("reportedSessionCount") or 0),
        }
        if field == "conflictingApps":
            entry["emptySessionCount"] = int(row.get("emptySessionCount") or 0)
        entry["values"] = [
            {"value": value, "sessionCount": count}
            for value, count in sorted(
                ((item["value"], int(item["sessionCount"])) for item in row.get("values") or []),
                key=lambda item: (-item[1], item[0]),
            )
            if count
        ][:FUNNEL_MEASUREMENT_VALUE_LIMIT]
        result.append(entry)
    return result


class CatalogService:
    def __init__(
        self, database: Database, asset_storage: AssetStorage | None = None,
        admin_bootstrap_secret: str | None = None,
        admin_session_ttl_seconds: int = 28_800,
        public_compatibility_stats_enabled: bool = False,
        operations_ingest_secret: str | None = None,
        web_installer_ingest_secret: str | None = None,
        admin_read_token_sha256: str | None = None,
        umami_stats: UmamiStats | None = None,
        gsc_stats: GscStats | None = None,
        app_store_configured: bool = False,
        opentopomap_contour_mode: str = "off",
        opentopomap_contour_allowlist: tuple[str, ...] = (),
        public_base_url: str = "https://api.terento.app",
        trusted_proxies: tuple[str, ...] = DEFAULT_TRUSTED_PROXIES,
    ) -> None:
        self.database = database
        self.trusted_proxy_networks = tuple(
            ipaddress.ip_network(item, strict=False) for item in trusted_proxies
        )
        self.asset_storage = asset_storage
        self.public_base_url = public_base_url
        self._preview_manifest_cache: tuple[float, bytes, int] | None = None
        self._preview_listed_styles: tuple[bytes, frozenset[str]] | None = None
        self._preview_manifest_lock = threading.Lock()
        self._preview_manifest_failed_at: float | None = None
        self._preview_manifest_generation = 0
        # projection -> (monotonic time the entry stays valid until, canonical rows or None after a failure).
        self._public_rows_cache: dict[str, tuple[float, list[dict[str, Any]] | None]] = {}
        self._public_rows_lock = threading.Lock()
        self.admin_bootstrap_secret = admin_bootstrap_secret
        self.admin_session_ttl_seconds = admin_session_ttl_seconds
        self.public_compatibility_stats_enabled = public_compatibility_stats_enabled
        self.operations_ingest_secret = operations_ingest_secret
        self.web_installer_ingest_secret = web_installer_ingest_secret
        self.admin_read_token_sha256 = admin_read_token_sha256
        self.umami_stats = umami_stats
        self.gsc_stats = gsc_stats
        self.app_store_configured = app_store_configured
        self.opentopomap_contour_mode = opentopomap_contour_mode
        self.opentopomap_contour_allowlist = frozenset(opentopomap_contour_allowlist)

    def health(self) -> bool:
        return self.database.health()

    def trusts_proxy(self, address: str) -> bool:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return False
        return any(ip in network for network in self.trusted_proxy_networks)

    def client_address_for(self, peer: str, forwarded_for: list[str]) -> str:
        """Return the rate-limit client address behind a trusted proxy.

        The rightmost X-Forwarded-For hop that is not itself a trusted proxy is
        the client the proxy saw. Headers from an untrusted peer, or malformed
        hops, are never trusted.
        """
        if not self.trusts_proxy(peer):
            return peer
        hops = [hop.strip() for value in forwarded_for for hop in value.split(",") if hop.strip()]
        for hop in reversed(hops):
            try:
                address = str(ipaddress.ip_address(hop))
            except ValueError:
                return peer
            if not self.trusts_proxy(address):
                return address
        return peer

    def receive_operational_observation(self, document: dict[str, Any]) -> bool:
        return self.database.record_operational_observation(validate_observation(document))

    def umami_health(self, *, probe: bool = True) -> dict[str, Any] | None:
        """The Umami connection for Health (None: Website stats not configured)."""
        if self.umami_stats is None:
            return None
        try:
            return self.umami_stats.health(probe=probe)
        except Exception:
            LOGGER.exception("website stats health failed")
            return {"status": "UNKNOWN", "reason": "", "httpStatus": None, "checkedAt": None, "lastSuccessAt": None}

    def operational_health(self) -> dict[str, Any]:
        snapshot = self.database.operational_health_snapshot()
        return {
            "schemaVersion": 1,
            "api": "HEALTHY",
            "database": "HEALTHY",
            **snapshot,
            "providers": self.admin_providers().get("providers", []),
            "umami": self.umami_health(),
        }

    def operational_report_context(self) -> dict[str, Any]:
        providers = []
        for provider in self.admin_providers().get("providers", []):
            if provider.get("id") not in KNOWN_PROVIDER_DEFINITIONS:
                continue
            detected_at = provider.get("latestReleaseDetectedAt")
            new_release_detected = False
            if detected_at:
                try:
                    parsed = datetime.fromisoformat(str(detected_at).replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    release_age = datetime.now(timezone.utc) - parsed.astimezone(timezone.utc)
                    new_release_detected = timedelta(0) <= release_age <= timedelta(days=7)
                except ValueError:
                    pass
            providers.append({
                "id": provider.get("id"),
                "name": provider.get("name"),
                **provider_catalog_health(provider),
                "latestRelease": provider.get("latestRelease"),
                "lastCollectionSuccess": provider.get("lastCollectionSuccess"),
                "latestReleaseDetectedAt": provider.get("latestReleaseDetectedAt"),
                "newReleaseDetectedInLast7Days": new_release_detected,
            })
        return {"schemaVersion": 1, "providers": providers}

    def catalog_response(self, *, include_maprando: bool = False, include_bbbike: bool = False,
                         include_osmapa: bool = False, include_luckymaps: bool = False,
                         include_openfietsmap: bool = False, include_tmz: bool = False,
                         include_bbbike_opentopo: bool = False,
                         preview: frozenset[str] = frozenset()) -> tuple[bytes, str, datetime]:
        rows, updated_at = self.database.catalog_snapshot()
        # Every released projection is a closed provider set. A new DB provider
        # must never leak into a client that rejects unknown identities.
        allowed = {"freizeitkarte", "opentopomap"}
        if include_maprando:
            allowed.add("maprando")
        if include_bbbike:
            allowed.add("bbbike")
        if include_osmapa:
            allowed.add("osmapa")
        if include_luckymaps:
            allowed.add("luckymaps")
        if include_openfietsmap:
            allowed.add("openfietsmap")
        if include_tmz:
            allowed.add("tmz")
        rows = [row for row in rows if row["provider_id"] in allowed]
        # A provider that has never been ACTIVE shows nothing to users: no
        # filter entry and no unavailable rows. A Debug build asks for it by
        # name (`?preview=`) to test it on a watch while it is still PAUSED.
        rows = [row for row in rows if not _never_activated(row) or row["provider_id"] in preview]
        if not include_bbbike_opentopo:
            # Released v3/v4 clients know only the first two BBBike map types.
            from .bbbike import LEGACY_MAP_TYPES
            rows = [row for row in rows
                    if row["provider_id"] != "bbbike" or not row.get("package_id")
                    or row.get("map_type") in LEGACY_MAP_TYPES]
        if any("provider_changed_at" in row for row in rows):
            # updatedAt (and so Last-Modified and ETag) covers only this
            # projection's providers, never one it does not publish.
            changes = [row["provider_changed_at"] for row in rows if row.get("provider_changed_at")]
            updated_at = max(changes, default=datetime(1970, 1, 1, tzinfo=timezone.utc))
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=timezone.utc)
        body = serialize_catalog(
            build_catalog(
                rows,
                updated_at,
                contour_mode=self.opentopomap_contour_mode,
                contour_allowlist=self.opentopomap_contour_allowlist,
            )
        )
        return body, catalog_etag(body), updated_at

    def catalog_v3_response(self) -> tuple[bytes, str, datetime]:
        return self.catalog_response(include_maprando=True)

    def catalog_v4_response(self) -> tuple[bytes, str, datetime]:
        return self.catalog_response(include_maprando=True, include_bbbike=True)

    def catalog_v5_response(self) -> tuple[bytes, str, datetime]:
        return self.catalog_response(include_maprando=True, include_bbbike=True, include_osmapa=True,
                                     include_bbbike_opentopo=True)

    def catalog_v6_response(self, preview: frozenset[str] = frozenset()) -> tuple[bytes, str, datetime]:
        # v6 = v5 + OpenFietsMap (1.3.0). Lucky Maps is never listed here: the
        # 1.3.0 downloader refuses the author's one redirect, so only v7 has it.
        return self.catalog_response(include_maprando=True, include_bbbike=True, include_osmapa=True,
                                     include_openfietsmap=True, include_bbbike_opentopo=True,
                                     preview=preview)

    def catalog_v7_response(self, preview: frozenset[str] = frozenset()) -> tuple[bytes, str, datetime]:
        # v7 = v6 + Lucky Maps, for 1.3.1 and later.
        return self.catalog_response(include_maprando=True, include_bbbike=True, include_osmapa=True,
                                     include_luckymaps=True, include_openfietsmap=True,
                                     include_bbbike_opentopo=True, preview=preview)

    def catalog_v8_response(self, preview: frozenset[str] = frozenset()) -> tuple[bytes, str, datetime]:
        # v8 = v7 + T-MZ, for 1.4.0 and later: the author's conditions (app
        # User-Agent, credit and link) are met only from that app version.
        return self.catalog_response(include_maprando=True, include_bbbike=True, include_osmapa=True,
                                     include_luckymaps=True, include_openfietsmap=True, include_tmz=True,
                                     include_bbbike_opentopo=True, preview=preview)

    def device_catalog_response(self) -> tuple[bytes, str, datetime]:
        rows, updated_at = self.database.device_catalog_snapshot()
        body = serialize_device_catalog(build_device_catalog(rows, updated_at))
        return body, device_catalog_etag(body), updated_at

    def installation_policy_response(self) -> tuple[bytes, str, datetime]:
        rows, updated_at = self.database.installation_policy_snapshot()
        body = serialize_installation_policy(build_installation_policy(rows, updated_at))
        return body, installation_policy_etag(body), updated_at

    def admin_providers(self) -> dict[str, Any]:
        rows = {str(row["provider_id"]): row for row in self.database.provider_rows()}
        providers: list[dict[str, Any]] = []
        for provider_id, definition in KNOWN_PROVIDER_DEFINITIONS.items():
            row = rows.get(provider_id, {})
            providers.append(_provider_summary_payload(definition, row))
        for provider_id, row in rows.items():
            if provider_id not in KNOWN_PROVIDER_DEFINITIONS:
                providers.append(_provider_summary_payload(None, row))
        providers.sort(key=lambda item: (str(item["name"]).casefold(), item["id"]))
        return {"schemaVersion": 1, "providers": providers}

    def admin_provider_detail(self, provider_id: str) -> dict[str, Any] | None:
        definition = KNOWN_PROVIDER_DEFINITIONS.get(provider_id)
        detail = self.database.provider_detail(provider_id)
        if detail is None and definition is None:
            return None
        payload = _provider_detail_payload(definition, detail or {})
        if detail is not None and definition is not None:
            payload["provider"]["activationGate"] = self.provider_activation_gate(
                provider_id,
                detail=detail,
            )
        return payload

    def provider_activation_gate(
        self,
        provider_id: str,
        *,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        definition = KNOWN_PROVIDER_DEFINITIONS.get(provider_id)
        if definition is None:
            raise LookupError("provider_not_found")
        resolved_detail = detail or self.database.provider_detail(provider_id) or {}
        runs = self.database.provider_runs(provider_id)
        return _provider_activation_gate(provider_id, resolved_detail, runs)

    def check_provider(
        self,
        provider_id: str,
        *,
        admin_user_id: int | None = None,
        request_id: str | None = None,
        scheduled: bool = False,
    ) -> dict[str, Any]:
        from .provider_rechecks import provider_lock, ensure_retry_allowed
        with provider_lock(self.database, provider_id):
            ensure_retry_allowed(self.database, provider_id)
            if scheduled and not self.database.due_provider_health_checks(provider_id):
                return {"status": "not_due"}
            return self._check_provider(
                provider_id, admin_user_id=admin_user_id, request_id=request_id, scheduled=scheduled
            )

    def _check_provider(
        self,
        provider_id: str,
        *,
        admin_user_id: int | None = None,
        request_id: str | None = None,
        scheduled: bool = False,
    ) -> dict[str, Any]:
        definition = KNOWN_PROVIDER_DEFINITIONS.get(provider_id)
        if definition is None:
            raise LookupError("provider_not_found")
        self.database.ensure_provider_definition(definition)
        sources = self.database.provider_download_urls(provider_id)
        source_updated_at = next(
            (
                _format_json_value(row.get("source_updated_at"))
                for row in sources
                if row.get("source_updated_at") is not None
            ),
            None,
        )
        result = run_provider_health_check(
            definition,
            download_urls=[str(row["source_url"]) for row in sources],
            source_updated_at=source_updated_at,
        )
        health_id = self.database.record_provider_health(
            result,
            audit=None if scheduled else {
                "admin_user_id": admin_user_id,
                "action": "provider.health_checked",
                "request_id": request_id,
                "details": {"status": result.status},
            },
        )
        health_payload = _format_json_value(result.as_database_values())
        return {
            "schemaVersion": 1,
            "id": provider_id,
            "healthCheckId": health_id,
            "health": health_payload,
        }

    def provider_health(self, provider_id: str) -> dict[str, Any] | None:
        detail = self.admin_provider_detail(provider_id)
        if detail is None:
            return None
        return {
            "schemaVersion": 1,
            "id": provider_id,
            "health": detail.get("health"),
            "healthHistory": detail.get("healthHistory", []),
        }

    def provider_runs(self, provider_id: str) -> dict[str, Any] | None:
        if self.admin_provider_detail(provider_id) is None:
            return None
        return {
            "schemaVersion": 1,
            "id": provider_id,
            "runs": _format_json_value(self.database.provider_runs(provider_id)),
        }

    def provider_audit(self, provider_id: str) -> dict[str, Any] | None:
        if self.admin_provider_detail(provider_id) is None:
            return None
        return {
            "schemaVersion": 1,
            "id": provider_id,
            "audit": _format_json_value(self.database.audit_rows(provider_id)),
        }

    def collect_provider(
        self,
        provider_id: str,
        *,
        admin_user_id: int | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        definition = KNOWN_PROVIDER_DEFINITIONS.get(provider_id)
        if definition is None:
            raise LookupError("provider_not_found")
        self.database.ensure_provider_definition(definition)
        if provider_id == "freizeitkarte":
            adapter = FreizeitkarteProviderAdapter()
        elif provider_id == "opentopomap":
            adapter = OpenTopoMapProviderAdapter(contour_mode=self.opentopomap_contour_mode)
        elif provider_id == "bbbike":
            from .bbbike import BBBikeProviderAdapter
            adapter = BBBikeProviderAdapter()
        elif provider_id == "osmapa":
            from .osmapa import OSMapaProviderAdapter
            adapter = OSMapaProviderAdapter()
        elif provider_id == "luckymaps":
            from .luckymaps import LuckyMapsProviderAdapter
            adapter = LuckyMapsProviderAdapter()
        elif provider_id == "openfietsmap":
            from .openfietsmap import OpenFietsMapProviderAdapter
            adapter = OpenFietsMapProviderAdapter()
        elif provider_id == "tmz":
            from .tmz import TMZProviderAdapter
            adapter = TMZProviderAdapter()
        elif provider_id == "maprando":
            from .maprando import MapRandoProviderAdapter
            adapter = MapRandoProviderAdapter()
        else:  # pragma: no cover - guarded by the known registry
            raise LookupError("provider_adapter_not_found")
        return _format_json_value(collect_provider_once(
            self.database, adapter,
            audit={"admin_user_id": admin_user_id, "request_id": request_id},
        ))

    def set_provider_status(
        self,
        provider_id: str,
        status: str,
        *,
        admin_user_id: int,
        request_id: str | None = None,
        reason: str | None = None,
    ) -> dict[str, Any] | None:
        definition = KNOWN_PROVIDER_DEFINITIONS.get(provider_id)
        if definition is None:
            raise LookupError("provider_not_found")
        if status not in {"ACTIVE", "PAUSED", "RETIRED"}:
            raise ValueError("invalid_provider_status")
        self.database.ensure_provider_definition(definition)
        from .provider_rechecks import provider_lock
        # A check/collect/recheck must not change the gate's evidence before the update commits.
        with provider_lock(self.database, provider_id) if status == "ACTIVE" else nullcontext():
            if status == "ACTIVE":
                gate = self.provider_activation_gate(provider_id)
                if not gate["canActivate"]:
                    raise ProviderActivationBlocked(gate)
            if not self.database.set_provider_status(
                provider_id,
                status,
                admin_user_id=admin_user_id,
                request_id=request_id,
                reason=reason,
            ):
                return None
        return {"id": provider_id, "status": status}

    def receive_support_report(self, body: bytes) -> tuple[dict[str, Any], str]:
        report = validate_support_report(body)
        return report, self.database.insert_support_report(report)

    def receive_web_installer_record(self, kind: str, body: bytes) -> bool:
        if kind == "events":
            row = validate_web_installer_event(body)
            if row["stage"] in ("CONNECT", "MAP_RESULT") and not row["is_test"] and (
                    row.get("model") or row.get("usb_product_id") is not None):
                try:
                    devices, mappings = self.database.identity_catalog()
                    row["canonical_device_model_id"], row["identity_resolution"] = web_installer_identity(
                        row, devices, mappings, self.database.web_installer_usb_models())
                except Exception:
                    # The scheduler resolves the model later; the record is kept.
                    LOGGER.exception("web installer identity resolution failed")
            return self.database.insert_web_installer_row("web_installer_event", row)
        return self.database.insert_web_installer_row("web_installer_relay_job", validate_relay_job(body))

    def web_installer(self, query: dict[str, str]) -> dict[str, Any]:
        """Admin read model for the Web installer page (test records excluded)."""
        period = query["period"]
        time_zone = _admin_time_zone(query.get("timeZone"))
        until = datetime.now(timezone.utc)
        since = period_start(period, now=until, time_zone=time_zone)
        events, jobs, tests = self.database.web_installer_rows(since, until)
        return {
            "schemaVersion": 1, "period": period, "timeZone": time_zone,
            "since": since.isoformat() if since else None, "until": until.isoformat(),
            "population": "web installer page loads and relay jobs; test records excluded",
            "testRecords": tests,
            **summarize_web_installer(events, jobs),
        }

    def website_stats(self, period: str, time_zone: str, *, last: bool = False) -> dict[str, Any]:
        """Website stats (Umami) for the Admin page: the blocks as data and as
        rendered markup. With ``last`` a cached result up to a day old answers
        at once while a background read refreshes it (``refreshing``). Never
        raises; the Umami key is not in the result."""
        period = period if period in ADMIN_PERIODS else "7d"
        stats = self.umami_stats
        snapshot = None
        if stats is not None:
            try:
                snapshot = stats.snapshot(period, time_zone, background=last)
            except Exception:
                LOGGER.exception("website stats failed")
        blocks = None if snapshot is None else {
            name: {**block, "fetchedAt": None if block["fetchedAt"] is None
                   else datetime.fromtimestamp(block["fetchedAt"], timezone.utc).isoformat()}
            for name, block in snapshot["blocks"].items()}
        return {
            "schemaVersion": 1,
            "configured": stats is not None,
            "period": period,
            "timeZone": time_zone,
            "startAt": None if snapshot is None else snapshot["startAt"],
            "endAt": None if snapshot is None else snapshot["endAt"],
            "blocks": blocks,
            "refreshing": bool(snapshot and snapshot.get("refreshing")),
            "html": website_stats_blocks(snapshot, dashboard_url=stats.settings.dashboard_url if stats else None),
        }

    def search_console(self, period: str = GSC_DEFAULT_PERIOD) -> dict[str, Any]:
        """Google Search (Search Console) for the Admin page: the blocks as data
        and as rendered markup, for its own period (Last 7 days, Last 30 days
        or All time; not the Admin period). Never raises; the key and token
        are not in the result or the log."""
        period = period if period in GSC_PERIODS else GSC_DEFAULT_PERIOD
        stats = self.gsc_stats
        snapshot = None
        if stats is not None:
            try:
                snapshot = stats.snapshot(period)
            except Exception as error:
                # No traceback: it could carry request details.
                LOGGER.error("GSC snapshot failed (%s)", type(error).__name__)
        blocks = None if snapshot is None else {
            name: {**block, "fetchedAt": None if block.get("fetchedAt") is None
                   else datetime.fromtimestamp(block["fetchedAt"], timezone.utc).isoformat()}
            for name, block in snapshot["blocks"].items()}
        return {
            "schemaVersion": 1,
            "configured": stats is not None,
            "period": period,
            "startDate": None if snapshot is None else snapshot.get("startDate"),
            "endDate": None if snapshot is None else snapshot.get("endDate"),
            "previousStartDate": None if snapshot is None else snapshot.get("previousStartDate"),
            "blocks": blocks,
            "html": search_console_blocks(snapshot, console_url=stats.console_url if stats else None),
        }

    def app_store(self, period: str = asc_stats.DEFAULT_PERIOD) -> dict[str, Any]:
        """App Store (Apple Analytics Reports) for the Admin page: the stored
        daily rows for its own period (Last 7 days, Last 30 days or All
        time; not the Admin period), as data and as rendered markup. Reads
        only the database; never raises; no key or token is involved."""
        period = period if period in asc_stats.PERIODS else asc_stats.DEFAULT_PERIOD
        try:
            snapshot = asc_stats.admin_snapshot(self.database, period, configured=self.app_store_configured)
        except Exception as error:
            LOGGER.error("App Store snapshot failed (%s)", type(error).__name__)
            snapshot = {"period": period, "configured": self.app_store_configured, "state": "unavailable",
                        "startDate": None, "endDate": None, "previousStartDate": None,
                        "updatedAt": None, "lastAttemptAt": None, "data": None}
        iso = lambda value: value.isoformat() if isinstance(value, datetime) else value
        payload = {key: iso(value) for key, value in snapshot.items() if key != "data"}
        return {"schemaVersion": 1, **payload, "data": snapshot["data"], "html": app_store_blocks(snapshot)}

    def web_installer_export(self, query: dict[str, str]) -> tuple[bytes, str]:
        """Every Web installer record of the page's period as CSV (test records
        excluded) and its file name."""
        period = query["period"]
        time_zone = _admin_time_zone(query.get("timeZone"))
        until = datetime.now(timezone.utc)
        since = period_start(period, now=until, time_zone=time_zone)
        events, jobs, _ = self.database.web_installer_rows(since, until)
        day = until.astimezone(ZoneInfo(time_zone)).date().isoformat()
        return web_installer_csv(events, jobs, time_zone), f"terento-web-installer-{period}-{day}.csv"

    def web_installer_chart(self, since: datetime | None, period: str, time_zone: str) -> dict[str, Any]:
        """Dashboard Web switch: web downloads and installs in the app chart shape."""
        until = datetime.now(timezone.utc)
        first = (self.database.web_installer_first_at() or until) if since is None else since
        start = since or first
        bucket = all_time_bucket(until - first) if period == "all" else PERIOD_BUCKETS.get(period, "hour")
        summary = web_installer_chart_summary(
            self.database.web_installer_trend(since, until, bucket=bucket, time_zone=time_zone))
        summary["trend"] = _fill_overview_trend_buckets(
            summary["trend"], bucket=bucket, since=start, until=until, all_time=period == "all", time_zone=time_zone,
        ) if summary["trend"] else []
        return {**summary, "bucket": bucket}

    def _overview_app_store(self, since: datetime, period: str, time_zone: str) -> dict[str, Any]:
        """App Store downloads per reported day. ``days`` holds only days that
        lie wholly in the period; ``previousTotal`` counts the same number of
        reported days one period earlier (7d and 30d only)."""
        zone = ZoneInfo(time_zone)
        today = datetime.now(timezone.utc).astimezone(zone).date()
        first = date(2024, 1, 1)
        if since.year > 1970:
            local = since.astimezone(zone)
            first = local.date() if local.time() == datetime.min.time() else local.date() + timedelta(days=1)
        summary = asc_stats.dashboard_downloads(self.database, first, today)
        previous_total = None
        length = {"7d": 7, "30d": 30}.get(period)
        reported = summary.get("reportedThrough")
        if length and reported and summary.get("firstDay"):
            last = min(today, date.fromisoformat(reported))
            start = max(first, date.fromisoformat(summary["firstDay"]))
            if start <= last and date.fromisoformat(summary["firstDay"]) <= start - timedelta(days=length):
                previous_total = sum(self.database.app_store_download_days(
                    start - timedelta(days=length), last - timedelta(days=length)).values())
        updated = summary.get("updatedAt")
        return {
            **summary, "periodFirstDay": first.isoformat(), "previousTotal": previous_total,
            "updatedAt": updated.isoformat() if isinstance(updated, datetime) else updated,
        }

    def _overview_previous(self, since: datetime | None, period: str, time_zone: str) -> dict[str, Any]:
        """The Dashboard tiles' values one period earlier, from the same read
        models as the tiles. All time has no earlier period."""
        window = previous_period(period, since=since, until=datetime.now(timezone.utc), time_zone=time_zone)
        if window is None:
            return {}
        start, end = window
        last = end - timedelta(microseconds=1)  # dateTo is inclusive
        counts: dict[str, Any] = {}
        for key, distribution in (("app", "app"), ("appStore", "appstore")):
            summary = _canonical_map_statistics_summary(self.database.map_statistics(
                {"dateFrom": start, "dateTo": last, "distribution": distribution}))
            counts[key] = {name: int(summary.get(name) or 0) for name in _OVERVIEW_COMPARED}
        web = web_installer_chart_summary(self.database.web_installer_trend(
            start, end, bucket=PERIOD_BUCKETS[period], time_zone=time_zone))
        counts["web"] = {name: int(web.get(name) or 0) for name in _OVERVIEW_COMPARED}
        counts["all"] = {name: sum(counts[key][name] for key in ("app", "appStore", "web")) for name in _OVERVIEW_COMPARED}
        github = self.database.github_downloads_snapshot(now=end, period=period, time_zone=time_zone)
        known = [int(item[key]) for item in github.get("trend") or [] for key in ("dmg_count", "zip_count")
                 if item.get(key) is not None]
        counts["github"] = sum(known) if known else None
        return counts

    def _overview_all(self, data: dict[str, Any], since: datetime, period: str, time_zone: str) -> dict[str, Any]:
        """Dashboard All view: app and web counts in the app chart grid, and
        the newest app and web results for Activity."""
        if data.get("available") is False:
            return {"available": False}
        bucket = str(data.get("bucket") or "day")
        until = datetime.now(timezone.utc)
        web = web_installer_chart_summary(
            self.database.web_installer_trend(None if period == "all" else since, until, bucket=bucket, time_zone=time_zone))
        trend = combine_trend_rows(list(data.get("trend") or []), web["trend"], bucket=bucket, time_zone=time_zone)
        if trend:
            trend = _fill_overview_trend_buckets(
                trend, bucket=bucket, since=since, until=until, all_time=period == "all", time_zone=time_zone)
        total = lambda key: int(data.get(key) or 0) + int(web.get(key) or 0)
        rate = lambda ok, bad: ok / (ok + bad) * 100 if ok + bad else None
        recent = [*(data.get("recentActivity") or []),
                  *self.database.web_installer_recent_results(None if period == "all" else since, until)]
        moment = lambda item: (item.get("occurred_at") if isinstance(item.get("occurred_at"), datetime)
                               else datetime.min.replace(tzinfo=timezone.utc))
        recent.sort(key=moment, reverse=True)
        return {
            "trend": trend, "bucket": bucket,
            "completedInstallCount": total("completedInstallCount"), "failedInstallCount": total("failedInstallCount"),
            "installSuccessRate": rate(total("completedInstallCount"), total("failedInstallCount")),
            "mapUpdateCount": total("mapUpdateCount"),
            "completedDownloadCount": total("completedDownloadCount"), "failedDownloadCount": total("failedDownloadCount"),
            "downloadSuccessRate": rate(total("completedDownloadCount"), total("failedDownloadCount")),
            "recentActivity": recent[:8],
        }

    def receive_app_funnel_event(self, body: bytes) -> tuple[dict[str, Any], bool]:
        event = validate_funnel_event(body)
        return event, self.database.insert_app_funnel_event(event)

    def app_funnel(self, query: dict[str, str]) -> dict[str, Any]:
        """Admin JSON read model for the app first-run funnel (distinct sessions)."""
        if set(query) - {"period", "timeZone"}:
            raise FunnelValidationError("unknown_filter")
        period = query.get("period") or "7d"
        if period not in ADMIN_PERIODS:
            raise FunnelValidationError("invalid_period")
        # Like the other Admin read models, an unknown zone falls back to UTC;
        # only Today depends on it (local midnight until now).
        time_zone = _admin_time_zone(query.get("timeZone"))
        until = datetime.now(timezone.utc)
        since = period_start(period, now=until, time_zone=time_zone)
        bucket = PERIOD_BUCKETS[period]
        summary = self.database.app_funnel_summary(
            since, until, trend_bucket=bucket, time_zone=time_zone, by_version=True, measurements=True,
        )
        counts = {(row["stage"], row["outcome"]): row["sessionCount"] for row in summary["stages"]}
        connected = counts.get(("DEVICE_CONNECT", "CONNECTED"), 0)
        previous = None
        window = previous_period(period, since=since, until=until, time_zone=time_zone)
        if window is not None:
            previous_since, previous_until = window
            previous_summary = self.database.app_funnel_summary(previous_since, previous_until)
            previous_counts = {
                (row["stage"], row["outcome"]): row["sessionCount"] for row in previous_summary["stages"]
            }
            previous = {
                "since": previous_since.isoformat(),
                "until": previous_until.isoformat(),
                "sessionCount": previous_summary["sessionCount"],
                "connectedSessionCount": previous_counts.get(("DEVICE_CONNECT", "CONNECTED"), 0),
                "neverConnectedSessionCount": previous_summary["neverConnectedSessionCount"],
                "approvedSessionCount": previous_summary.get("approvedSessionCount", 0),
            }
        return {
            "schemaVersion": 1,
            "period": period,
            "timeZone": time_zone,
            "since": since.isoformat() if since else None,
            "until": until.isoformat(),
            "population": "distinct app sessions; local test builds excluded; separate from install, update and download statistics",
            "sessionCount": summary["sessionCount"],
            "neverConnectedSessionCount": summary["neverConnectedSessionCount"],
            "journey": {
                "sessionCount": summary["sessionCount"],
                "connectedSessionCount": connected,
                "approvedSessionCount": summary.get("approvedSessionCount", 0),
            },
            "neverConnected": {
                "sessionCount": summary["neverConnectedSessionCount"],
                "withoutConnectionSignalCount": summary.get("neverConnectedWithoutSignalCount", 0),
                "outcomes": _funnel_outcome_rows(summary.get("neverConnectedOutcomes") or []),
            },
            "previous": previous,
            "versions": [
                {
                    "version": row["version"],
                    "sessionCount": row["sessionCount"],
                    "connectedSessionCount": row["connectedSessionCount"],
                    "approvedSessionCount": row["approvedSessionCount"],
                    "neverConnected": {
                        "sessionCount": row["neverConnectedSessionCount"],
                        "withoutConnectionSignalCount": row["neverConnectedWithoutSignalCount"],
                        "outcomes": _funnel_outcome_rows(row["neverConnectedOutcomes"]),
                    },
                }
                for row in sorted(summary.get("versions") or [],
                                  key=lambda row: release_version_order(row["version"]), reverse=True)
            ],
            "bucket": bucket,
            "trend": _funnel_trend(summary.get("trend") or [], bucket=bucket, since=since,
                                   until=until, time_zone=time_zone),
            "stages": [
                {
                    "stage": stage,
                    "outcomes": [
                        {"outcome": outcome, "sessionCount": counts.get((stage, outcome), 0)}
                        for outcome in sorted(outcomes)
                    ],
                }
                for stage, outcomes in FUNNEL_OUTCOMES.items()
            ],
            "modelsNeedingReview": self._funnel_model_catalog_status(summary["modelsNeedingReview"]),
            "measurements": _funnel_measurements(summary.get("measurements") or {}, counts),
        }

    def _funnel_model_catalog_status(self, models: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Add what the current installation policy says about each waiting model.

        Diagnostic only: it explains a PENDING result in Admin and never grants
        or revokes write authority. Matching is the policy's exact normalized
        base model, never a family or prefix.
        """
        if not models:
            return []
        try:
            rows, updated_at = self.database.installation_policy_snapshot()
            devices = build_installation_policy(rows, updated_at)["devices"]
        except Exception:
            LOGGER.exception("installation policy unavailable for the first-run model status")
            return [{**item, "catalogStatus": "UNAVAILABLE"} for item in models]
        result = []
        for item in models:
            key = _funnel_model_key(item.get("baseModel"))
            candidates = [row for row in devices if _funnel_model_key(row.get("baseModel")) == key]
            active = [row for row in candidates if row.get("active")]
            capabilities = {row.get("mapCapable") for row in active}
            if not candidates:
                status = "NOT_IN_CATALOG"
            elif not active:
                status = "WITHDRAWN"
            elif None in capabilities:
                status = "MAPS_UNKNOWN"
            elif capabilities == {True}:
                status = "APPROVED_NOW"
            elif capabilities == {False}:
                status = "NO_MAPS"
            else:
                status = "MIXED"
            result.append({**item, "catalogStatus": status})
        return result

    def receive_map_event(self, body: bytes) -> tuple[dict[str, Any], bool]:
        event = validate_map_event(body)
        if event["providerId"] not in KNOWN_PROVIDER_DEFINITIONS:
            raise MapEventValidationError("unknown_provider")
        inserted = self.database.insert_map_event(event)
        return event, inserted

    def map_statistics(self, query: dict[str, str]) -> dict[str, Any]:
        period = str(query.get("period") or "all").strip().lower()
        if period not in ADMIN_PERIODS:
            raise MapEventValidationError("invalid_period_filter")
        time_zone = _admin_time_zone(query.get("timeZone"))
        source = str(query.get("source") or "all").strip().lower()
        if source not in {"all", "app", "appstore", "web"}:
            raise MapEventValidationError("invalid_source_filter")
        filter_query = {
            key: value for key, value in query.items()
            if key not in {"detailPage", "detailPageSize", "period", "timeZone", "source"}
        }
        start = period_start(period, now=datetime.now(timezone.utc), time_zone=time_zone)
        if start is not None:
            filter_query["dateFrom"] = start.isoformat()
        filters = validate_statistics_filters(filter_query)
        if source in APP_DISTRIBUTIONS:
            # App is the directly downloaded app, App Store the Mac App Store
            # build (owner request 2026-10-30); All and Web keep both.
            filters["distribution"] = source
        population_filters = {
            key: value for key, value in filters.items()
            if key not in {"eventType", "outcome", "eventId"}
        }
        try:
            detail_page = max(1, int(query.get("detailPage", "1") or "1"))
            detail_page_size = int(query.get("detailPageSize", "25") or "25")
        except (TypeError, ValueError) as exc:
            raise MapEventValidationError("invalid_detail_pagination") from exc
        if detail_page_size not in {25, 50}:
            raise MapEventValidationError("invalid_detail_page_size")
        # All sums app and web results, App, App Store and Web show one source
        # (owner decisions 2026-10-11, 2026-10-13 and 2026-10-30); Event detail
        # stays app reports only.
        def source_rows(population: dict[str, Any]) -> list[dict[str, Any]]:
            return [*(self.database.map_statistics(population) if source != "web" else []),
                    *(self.database.web_installer_map_statistics(population) if source in {"all", "web"} else [])]

        rows = source_rows(population_filters)
        all_time_filters = {
            key: value for key, value in population_filters.items()
            if key not in {"dateFrom", "dateTo"}
        }
        all_time_rows = rows if all_time_filters == population_filters else source_rows(all_time_filters)
        rows = [
            {
                **row,
                "display_name": _admin_map_display_name(
                    row.get("map_package_name"),
                    row.get("region"),
                    row.get("map_package_id"),
                ),
                "region_display_name": _admin_region_display_name(
                    row.get("canonical_region_id"),
                    row.get("region_country"),
                    row.get("region"),
                    row.get("map_package_name"),
                ),
                "region_identity": _admin_region_identity(
                    row.get("canonical_region_id"),
                    row.get("region_country"),
                    row.get("region"),
                ),
                "country_scope": region_country_scope(
                    row.get("provider_id"), row.get("region"), row.get("canonical_region_id"),
                ),
            }
            for row in rows
        ]
        detail_source_rows = (
            [] if source == "web"
            else [row for row in rows if row.get("source") != "web"] if filters == population_filters
            else self.database.map_statistics(filters)
        )
        detail_total = len(detail_source_rows)
        detail_pages = max(1, (detail_total + detail_page_size - 1) // detail_page_size)
        detail_page = min(detail_page, detail_pages)
        detail_rows = detail_source_rows[
            (detail_page - 1) * detail_page_size:detail_page * detail_page_size
        ]
        detail_rows = [
            {
                **row,
                "first_occurred_at": row.get("first_event_at", row.get("first_occurred_at")),
                "last_occurred_at": row.get("last_event_at", row.get("last_occurred_at")),
                "display_name": _admin_map_display_name(
                    row.get("map_package_name"),
                    row.get("region"),
                    row.get("map_package_id"),
                ),
                "region_display_name": _admin_region_display_name(
                    row.get("canonical_region_id"),
                    row.get("region_country"),
                    row.get("region"),
                    row.get("map_package_name"),
                ),
                "region_identity": _admin_region_identity(
                    row.get("canonical_region_id"),
                    row.get("region_country"),
                    row.get("region"),
                ),
            }
            for row in detail_rows
        ]
        linkage = self.database.map_statistics_linkage(population_filters)
        trend_filters = dict(population_filters)
        if period == "all" and "dateFrom" not in trend_filters:
            observed_starts = [
                row.get("first_occurred_at") for row in rows
                if isinstance(row.get("first_occurred_at"), datetime)
            ]
            if observed_starts:
                trend_filters["dateFrom"] = min(observed_starts)
        trend, bucket = self.database.map_statistics_trend(
            trend_filters, period=period, time_zone=time_zone,
            **({"web_only": True} if source == "web" else {"include_web": source == "all"}),
        )
        payload = {
            "schemaVersion": 1,
            "filters": {**query, "period": period, "source": source},
            "source": source,
            "generatedAt": datetime.now(timezone.utc),
            "rows": rows,
            "summary": _map_statistics_summary(rows),
            "allTimeSummary": _map_statistics_summary(all_time_rows),
            "trend": trend,
            "bucket": bucket,
            "timeZone": time_zone,
            "detailRows": detail_rows,
            "detailTotal": detail_total,
            "detailEventCount": sum(int(row.get("event_count") or 0) for row in detail_source_rows),
            "detailPage": detail_page,
            "detailPageSize": detail_page_size,
            "linkage": linkage,
        }
        payload["revisions"] = statistics_revisions(payload)
        return payload

    def admin_overview(
        self, period: str = "24h", time_zone: str = "UTC",
    ) -> dict[str, Any]:
        if period not in ADMIN_PERIODS:
            period = "24h"
        time_zone = _admin_time_zone(time_zone)
        since = period_start(
            period, now=datetime.now(timezone.utc), time_zone=time_zone,
        ) or datetime(1970, 1, 1, tzinfo=timezone.utc)

        def section(name: str, reader: Any, fallback: Any) -> Any:
            # Section-level resilience (ADM-26): one failing read model marks
            # only its card unavailable; the Dashboard keeps rendering.
            try:
                return reader()
            except Exception:
                LOGGER.exception("admin overview section %s failed", name)
                return fallback

        unavailable = {"available": False}
        providers_payload = section("providers", self.admin_providers, None)
        providers = (providers_payload or {}).get("providers", []) if providers_payload else []

        def system_health() -> dict[str, Any]:
            snapshot = self.database.operational_health_snapshot()
            # Umami: the latest read only; the Dashboard never waits for it.
            return {
                "schemaVersion": 1, "api": "HEALTHY", "database": "HEALTHY",
                **snapshot, "providers": providers, "umami": self.umami_health(probe=False),
            }

        # Keep map-operation telemetry and compatibility evidence as
        # distinct stored domains. The read model may reconcile a missing
        # provider success without changing either public API payload.
        data = section("map", lambda: self.database.admin_overview_map_snapshot(
            since, period=period, time_zone=time_zone,
        ), dict(unavailable))
        return {
            "schemaVersion": 1,
            "period": period,
            "timeZone": time_zone,
            "since": since,
            "data": data,
            # All time App downloads share the map charts' grid (one Dashboard
            # time axis); the other periods already use one bucket rule.
            "downloads": section("downloads", lambda: self.database.github_downloads_snapshot(
                time_zone=time_zone, period=period,
                all_time_grid=data.get("bucket") if isinstance(data, dict) else None,
            ), dict(unavailable)),
            "providers": providers,
            "system": section("system", system_health, dict(unavailable)),
            # Apple's App Store downloads, reported days only. App downloads
            # adds them to the GitHub counters (owner decision 2026-12-22).
            **({"appStoreDownloads": section("appStoreDownloads", lambda: self._overview_app_store(since, period, time_zone),
                                             dict(unavailable))} if self.app_store_configured else {}),
            # "data" stays app only and "web" web only; "all" sums both for the
            # default All view and the Activity list (owner decision 2026-10-11).
            # "app" and "appStore" split "data" into the directly downloaded app
            # and the Mac App Store build (owner request 2026-10-30).
            **{key: section(key, lambda distribution=distribution: self.database.admin_overview_map_snapshot(
                since, period=period, time_zone=time_zone, distribution=distribution,
            ), dict(unavailable)) for key, distribution in (("app", "app"), ("appStore", "appstore"))},
            "web": section("web", lambda: self.web_installer_chart(since, period, time_zone), dict(unavailable)),
            "all": section("all", lambda: self._overview_all(data, since, period, time_zone), dict(unavailable)),
            "previous": section("previous", lambda: self._overview_previous(
                None if period == "all" else since, period, time_zone), {}),
            "failedUpdates": section(
                "failedUpdates",
                lambda: {"openCount": self.database.open_failed_update_count()},
                dict(unavailable),
            ),
            "supportReports": section(
                "supportReports",
                lambda: {"openCount": self.database.support_report_open_count()},
                dict(unavailable),
            ),
        }

    def asset_response(self, request_path: str) -> tuple[bytes, str, str] | None:
        if self.asset_storage is None:
            return None
        return self.asset_storage.read_public_path(request_path)

    def attach_provider_previews(self, detail: dict[str, Any], provider_id: str) -> None:
        """Add the preview switch and layer results to an admin provider detail."""
        from .map_preview.store import PreviewDatabase

        provider = detail.get("provider", detail)
        try:
            db = PreviewDatabase(self.database)
            provider["previews"] = {
                "enabled": db.provider_preview_states().get(provider_id, False),
                "layers": [_format_json_value(row) for row in db.provider_layers(provider_id)],
            }
        except Exception:  # pragma: no cover - pre-migration database
            LOGGER.exception("map preview state unavailable")
            provider["previews"] = None

    def preview_store(self):
        from .map_preview.publish import PreviewStore

        if self.asset_storage is None:
            return None
        return PreviewStore(self.asset_storage.root)

    def preview_tile_response(self, request_path: str) -> tuple[bytes, str] | None:
        store = self.preview_store()
        if store is None:
            return None
        # Only styles the public manifest lists are served. A provider that is
        # not ACTIVE (or has previews off) may have tiles on disk, drawn
        # ahead of its launch, but they must not be reachable by URL.
        from .map_preview.publish import TILE_PATH

        match = TILE_PATH.fullmatch(request_path)
        if match is None or match["style"] not in self.preview_listed_styles():
            return None
        return store.tile(request_path)

    def preview_listed_styles(self) -> frozenset[str]:
        """Style ids in the current public manifest (cached with the manifest).

        Tiles must keep working while the database is slow or down: a failed
        manifest build keeps the last known styles (or, before any build, the
        styles that are always listed) and is retried at most every 10 s.
        """
        cached = self._preview_listed_styles
        failed = self._preview_manifest_failed_at
        if failed is not None and time.monotonic() - failed < 10:
            return cached[1] if cached is not None else _ALWAYS_LISTED_PREVIEW_STYLES
        try:
            body = self.preview_manifest_response()
        except Exception:
            LOGGER.exception("preview manifest unavailable; tiles use the last known styles")
            self._preview_manifest_failed_at = time.monotonic()
            return cached[1] if cached is not None else _ALWAYS_LISTED_PREVIEW_STYLES
        self._preview_manifest_failed_at = None
        if cached is not None and cached[0] is body:
            return cached[1]
        styles = frozenset(
            str(style.get("id")) for style in json.loads(body).get("styles", []) if isinstance(style, dict)
        )
        self._preview_listed_styles = (body, styles)
        return styles

    def preview_manifest_response(self) -> bytes:
        """Public preview manifest, rebuilt from the database at most once a minute."""
        # A build that overlaps a preview switch keeps its older generation and is never served.
        generation = self._preview_manifest_generation
        cached = self._preview_manifest_cache
        if cached is not None and cached[2] == generation and time.monotonic() - cached[0] < 60:
            return cached[1]
        # One rebuild at a time: a burst of tile requests after expiry waits
        # for it instead of each running the database queries.
        with self._preview_manifest_lock:
            cached = self._preview_manifest_cache
            if cached is not None and cached[2] == generation and time.monotonic() - cached[0] < 60:
                return cached[1]
            return self._build_preview_manifest(generation)

    def _build_preview_manifest(self, generation: int) -> bytes:
        from .map_preview.areas import load_areas
        from .map_preview.manifest import build_manifest
        from .map_preview.store import PreviewDatabase

        store = self.preview_store()
        release = store.current_release() if store is not None else None
        db = PreviewDatabase(self.database)
        enabled = db.enabled_providers()
        layers = {
            key: row for key, row in db.layers().items()
            if row.get("provider_id") in enabled
        }
        document = build_manifest(
            areas=load_areas(),
            layers=layers,
            published=store.layers(release) if (store is not None and release) else set(),
            scores=db.scores(),
            release=release,
            public_base_url=self.public_base_url,
            enabled_providers=enabled,
        )
        body = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._preview_manifest_cache = (time.monotonic(), body, generation)
        return body

    def receive_compatibility_event(self, body: bytes) -> bool:
        return self.database.insert_compatibility_event(validate_event(body))

    def compatibility_statistics(self) -> list[dict[str, Any]]:
        return self._canonicalize_statistics(self.database.compatibility_statistics())

    def compatibility_diagnostic_summary(self, distribution: str | None = None) -> dict[str, dict[str, int]]:
        """Open problems and pending identities per identity, counted in SQL.

        Attempt, success and failure counts come from the statistics view rows;
        open problems use the canonical Needs attention predicate and unit
        (operations). ``distribution`` (``app`` or ``appstore``) limits both to
        that part of the app results.
        """
        if distribution is None:
            pending = self.database.identity_pending_counts()
            by_identity = self.database.installation_problem_counts()["byIdentity"]
        else:
            pending = self.database.identity_pending_counts(distribution=distribution)
            by_identity = self.database.installation_problem_counts(distribution=distribution)["byIdentity"]
        return {
            identity: {
                "errors": int(by_identity.get(identity, 0)),
                "open_errors": int(by_identity.get(identity, 0)),
                "identity_pending": int(pending.get(identity, 0)),
            }
            for identity in {*pending, *by_identity}
        }

    def installation_problem_count(self, identity_key: str) -> int:
        return int(self.database.installation_problem_counts(identity_key)["byIdentity"].get(identity_key, 0))

    def compatibility_identity_details(self, status: str, *, device_id: str = "", identity: str | list[str] = "", catalog: Any = None) -> list[dict[str, Any]]:
        return self.database.compatibility_identity_details(status, device_id=device_id, identity=identity, catalog=catalog)

    def compatibility_identity_history(self, *, device_id: str = "", identity: str = "") -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Active and resolved results of one identity, sharing one catalog load."""
        catalog = self.database.identity_catalog()
        return tuple(  # type: ignore[return-value]
            self.compatibility_identity_details(status, device_id=device_id, identity=identity, catalog=catalog)
            for status in ("ACTIVE", "RESOLVED")
        )

    def compatibility_issue_queue_operations(self) -> list[dict[str, Any]]:
        return self.database.compatibility_issue_queue_operations()

    def compatibility_resolved_operation_details(self) -> list[dict[str, Any]]:
        return self.database.compatibility_resolved_operation_details()

    def admin_devices(self) -> dict[str, Any]:
        rows, sync = self.database.admin_device_snapshot()
        return _admin_device_payload(rows, sync)

    def update_issue_queue_diagnostics(self, *, planned: bool = False):
        return self.database.update_issue_queue_diagnostics(planned=planned)

    def update_device_authorization(
        self,
        device_id: str,
        support_status: str,
        *,
        admin_user_id: int | None = None,
        reason: str | None = None,
        note: str | None = None,
    ) -> bool:
        """Keep the legacy backend enum as operator metadata for the Admin UI."""
        return self.database.update_device_support_status(
            device_id,
            support_status,
            admin_user_id=admin_user_id,
            reason=reason,
            note=note,
        )

    def update_diagnostic_lifecycle(
        self,
        operation_key: str,
        *,
        new_status: str,
        admin_user_id: int | None,
        resolution_reason: str | None = None,
        resolution_note: str | None = None,
        linked_github_issue: str | None = None,
        reopen_only_note_prefix: str | None = None,
    ) -> int:
        return self.database.update_diagnostic_lifecycle(
            operation_key,
            new_status=new_status,
            admin_user_id=admin_user_id,
            resolution_reason=resolution_reason,
            resolution_note=resolution_note,
            linked_github_issue=linked_github_issue,
            reopen_only_note_prefix=reopen_only_note_prefix,
        )

    def review_update_diagnostic(self, diagnostic_id: str, **kwargs: Any) -> bool:
        return self.database.review_update_diagnostic(diagnostic_id, **kwargs)

    def update_diagnostic_issue(
        self,
        operation_key: str,
        *,
        linked_github_issue: str | None,
        admin_user_id: int | None,
    ) -> int:
        return self.database.update_diagnostic_issue(
            operation_key,
            linked_github_issue=linked_github_issue,
            admin_user_id=admin_user_id,
        )

    def plan_diagnostic(self, operation_key: str, **kwargs: Any) -> int:
        return self.database.plan_diagnostic(operation_key, **kwargs)

    def resolve_compatibility_identity(
        self,
        operation_key: str,
        *,
        action: str,
        canonical_device_model_id: str | None,
        admin_user_id: int | None,
        reason: str | None = None,
        note: str | None = None,
    ) -> int:
        # Web installer results use the same form with a ``web:`` key.
        if operation_key.strip().startswith("web:"):
            return self.database.resolve_web_installer_identity(
                operation_key.strip().removeprefix("web:"),
                action=action,
                canonical_device_model_id=canonical_device_model_id,
                admin_user_id=admin_user_id,
                reason=reason,
                note=note,
            )
        return self.database.resolve_compatibility_identity(
            operation_key,
            action=action,
            canonical_device_model_id=canonical_device_model_id,
            admin_user_id=admin_user_id,
            reason=reason,
            note=note,
        )

    def update_public_compatibility_review(
        self,
        device_id: str,
        *,
        action: str,
        admin_user_id: int | None,
        note: str | None = None,
    ) -> bool:
        return self.database.update_public_compatibility_review(
            device_id,
            action=action,
            admin_user_id=admin_user_id,
            note=note,
        )

    def admin_review_summary(self) -> dict[str, Any]:
        return self.database.admin_review_summary()

    def set_missing_diagnostic_review(
        self,
        event_id: str,
        *,
        status: str,
        admin_user_id: int | None,
        note: str | None = None,
        request_id: str | None = None,
    ) -> bool:
        return self.database.set_missing_diagnostic_review(
            event_id,
            status=status,
            admin_user_id=admin_user_id,
            note=note,
            request_id=request_id,
        )

    def local_test_data(self) -> dict[str, Any]:
        summary = dict(self.database.local_test_telemetry_summary())
        # Local support reports appear only here; a failed read marks only
        # their card unavailable.
        try:
            summary["supportReports"] = self.database.support_reports(status="ALL", local=True, limit=50)
        except Exception:
            LOGGER.exception("local support report summary failed")
            summary["supportReports"] = {"available": False}
        return summary

    def purge_local_test_data(
        self, *, admin_user_id: int | None, request_id: str | None = None,
    ) -> dict[str, int]:
        return dict(self.database.purge_local_test_telemetry(
            admin_user_id=admin_user_id,
            request_id=request_id,
        ))

    def admin_is_configured(self) -> bool:
        return self.database.admin_user_count() > 0

    def setup_admin(self, username: str, password: str, bootstrap_secret: str) -> dict[str, Any]:
        if self.admin_is_configured():
            raise AdminValidationError("An administrator account already exists.")
        if not self.admin_bootstrap_secret or not hmac.compare_digest(
            bootstrap_secret.encode(), self.admin_bootstrap_secret.encode()
        ):
            raise AdminValidationError("The deployment secret is incorrect.")
        return self.database.create_admin_user(validate_username(username), hash_password(password))

    def login_admin(self, username: str, password: str) -> tuple[str, str]:
        user = self.database.admin_user_by_username(username.strip())
        valid = verify_password(password, user["password_hash"] if user else UNKNOWN_USER_PASSWORD_HASH)
        if not user or not valid:
            raise AdminValidationError("Incorrect username or password.")
        session_token, csrf_token = new_token(), new_token()
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=self.admin_session_ttl_seconds)
        self.database.create_admin_session(
            int(user["id"]), token_hash(session_token), token_hash(csrf_token), expires_at
        )
        return session_token, csrf_token

    def admin_session(self, session_token: str | None) -> dict[str, Any] | None:
        if not session_token:
            return None
        return self.database.admin_session(token_hash(session_token))

    def csrf_valid(self, session: dict[str, Any], csrf_token: str | None) -> bool:
        return bool(csrf_token) and hmac.compare_digest(
            str(session["csrf_token_hash"]), token_hash(str(csrf_token))
        )

    def logout_admin(self, session_token: str | None) -> None:
        if session_token:
            self.database.delete_admin_session(token_hash(session_token))

    def update_admin_account(
        self, user: dict[str, Any], username: str, current_password: str,
        new_password: str, new_password_confirmation: str,
        session_token: str | None = None,
    ) -> dict[str, Any]:
        if not verify_password(current_password, user["password_hash"]):
            raise AdminValidationError("Current password is incorrect.")
        normalized_username = validate_username(username)
        password_hash = user["password_hash"]
        if new_password or new_password_confirmation:
            if new_password != new_password_confirmation:
                raise AdminValidationError("New passwords do not match.")
            password_hash = hash_password(validate_password(new_password))
        return self.database.update_admin_user(
            int(user["id"]), normalized_username, password_hash,
            keep_session_hash=token_hash(session_token) if session_token else None,
        )

    def public_statistics(self, limit: int) -> list[dict[str, Any]]:
        return self._public_rows("statistics", limit, self.database.public_compatibility_statistics)

    def public_models(self, limit: int) -> list[dict[str, Any]]:
        return self._public_rows("models", limit, self.database.public_compatibility_models)

    def _public_rows(self, projection: str, limit: int, load: Any) -> list[dict[str, Any]]:
        """Public statistics projections, recomputed at most once a minute whatever the limit."""
        if not self.public_compatibility_stats_enabled:
            raise LookupError("disabled")
        # One full-size result per projection, so varying ?limit= cannot bypass it; the lock
        # lets one request recompute while the others wait for its result.
        with self._public_rows_lock:
            valid_until, rows = self._public_rows_cache.get(projection, (0.0, None))
            if time.monotonic() >= valid_until:
                try:
                    rows = self._canonicalize_statistics(load(PUBLIC_ROWS_MAX_LIMIT))
                    self._public_rows_cache[projection] = (time.monotonic() + 60, rows)
                except Exception:
                    # During an outage, waiters get the last result (or a fast failure)
                    # instead of queueing behind one database timeout after another.
                    self._public_rows_cache[projection] = (time.monotonic() + 10, rows)
                    if rows is None:
                        raise
            elif rows is None:
                raise RuntimeError("public statistics unavailable")
        return rows[:limit]

    @staticmethod
    def _canonicalize_statistics(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Apply the one status classifier before any consumer renders rows."""
        canonical: list[dict[str, Any]] = []
        for row in rows:
            successful = int(row.get("successful_install_count") or 0)
            recognized = (
                row.get("recognized_map_capable_evidence") is True
                or successful > 0
            )
            status = calculate_compatibility_status(
                successful_install_count=successful,
                recognized_map_capable_evidence=recognized,
            )
            canonical.append({
                **row,
                "calculated_status": status.value if status else None,
                "recognized_map_capable_evidence": recognized,
            })
        return canonical


def make_handler(service: CatalogService) -> type[BaseHTTPRequestHandler]:
    request_times: dict[str, deque[float]] = defaultdict(deque)
    request_windows: dict[str, int] = {}
    rate_lock = threading.Lock()
    sweep_counter = [0]

    class Handler(BaseHTTPRequestHandler):
        server_version = "TerentoCatalog"
        sys_version = ""
        timeout = REQUEST_SOCKET_TIMEOUT_SECONDS
        # While set, an Admin GET render for the read-only agent is captured
        # here instead of being written (GET /internal/attention?page=).
        _agent_capture: dict[str, Any] | None = None

        def send_response(self, code: int, message: str | None = None) -> None:
            if self._agent_capture is not None:
                # Every agent-readable answer goes through the captured helpers;
                # a direct write (asset, CSV) is refused, never sent half-captured.
                raise RuntimeError("direct response during an agent page read")
            super().send_response(code, message)

        def _client_ip(self) -> str:
            return service.client_address_for(
                self.client_address[0], self.headers.get_all("X-Forwarded-For") or [],
            )

        def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
            self._handle_request(send_body=True)

        def do_HEAD(self) -> None:  # noqa: N802 - stdlib handler API
            self._handle_request(send_body=False)

        def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
            request_path = urlsplit(self.path).path
            if request_path == "/internal/attention":
                self._handle_attention_action()
                return
            if request_path == "/internal/operations/observations":
                self._handle_operational_observation()
                return
            if request_path in {"/internal/web-installer/events", "/internal/web-installer/relay-jobs"}:
                self._handle_web_installer_record(request_path.rsplit("/", 1)[1])
                return
            if request_path == "/map-events":
                self._handle_map_event()
                return
            if request_path == "/app-funnel/events":
                self._handle_app_funnel_event()
                return
            if request_path == "/support/reports":
                self._handle_support_report()
                return
            if request_path == "/compatibility/events":
                self._handle_compatibility_event()
                return
            if request_path.startswith("/admin"):
                # A database failure (restart, deadlock) answers 503 instead of dropping the socket.
                try:
                    if re.fullmatch(r"/admin/providers/[a-z0-9][a-z0-9._-]{0,159}/(?:state|check|collect|retire|rechecks|health-schedule|downloads|previews)", request_path):
                        self._handle_provider_post(request_path)
                    else:
                        self._handle_admin_post(request_path)
                except Exception:
                    LOGGER.exception("admin POST failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "admin_unavailable"}, send_body=True, cache_control="no-store")
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"}, send_body=True, cache_control="no-store")

        def _handle_operational_observation(self) -> None:
            client = (f"operational-observation:{self._client_ip()}", 30, 60)
            if self._rate_limited(client):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}, send_body=True, cache_control="no-store", noindex=True)
                return
            if not self._operations_authorized():
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"}, send_body=True, cache_control="no-store", noindex=True)
                return
            document = self._read_json()
            if document is None:
                return
            if self._rate_limited(client, record=True):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}, send_body=True, cache_control="no-store", noindex=True)
                return
            try:
                inserted = service.receive_operational_observation(document)
            except OperationalObservationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, send_body=True, cache_control="no-store", noindex=True)
                return
            except Exception:
                LOGGER.exception("operational observation storage failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "operations_unavailable"}, send_body=True, cache_control="no-store", noindex=True)
                return
            self._send_json(
                HTTPStatus.CREATED if inserted else HTTPStatus.OK,
                {"status": "stored" if inserted else "duplicate"},
                send_body=True,
                cache_control="no-store",
                noindex=True,
            )

        def _handle_web_installer_record(self, kind: str) -> None:
            reply = lambda status, body: self._send_json(status, body, send_body=True, cache_control="no-store", noindex=True)
            raw = self._intake_body(
                (f"web-installer:{self._client_ip()}", WEB_INSTALLER_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS),
                max_bytes=MAX_WEB_INSTALLER_BYTES, noindex=True,
                authorized=lambda: self._bearer_matches(service.web_installer_ingest_secret),
            )
            if raw is None:
                return
            try:
                inserted = service.receive_web_installer_record(kind, raw)
            except WebInstallerValidationError as exc:
                return reply(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception:
                LOGGER.exception("web installer record storage failed")
                return reply(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "web_installer_unavailable"})
            reply(HTTPStatus.CREATED if inserted else HTTPStatus.OK, {"status": "stored" if inserted else "duplicate"})

        def _operations_authorized(self) -> bool:
            return self._bearer_matches(service.operations_ingest_secret)

        def _admin_read_authorized(self) -> bool:
            # Only the token's SHA-256 digest is configured on the server.
            authorization = self.headers.get("Authorization", "")
            supplied = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
            return bool(
                service.admin_read_token_sha256
                and 32 <= len(supplied) <= 512
                and hmac.compare_digest(
                    hashlib.sha256(supplied.encode()).hexdigest().encode(),
                    service.admin_read_token_sha256.encode(),
                )
            )

        def _bearer_matches(self, configured_secret: str | None) -> bool:
            authorization = self.headers.get("Authorization", "")
            supplied_secret = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
            return bool(
                configured_secret
                and supplied_secret
                and hmac.compare_digest(supplied_secret.encode(), configured_secret.encode())
            )

        def _handle_attention(self, *, send_body: bool) -> None:
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
            if "page" in query:
                self._handle_attention_page(query["page"][-1], send_body=send_body)
                return
            client = (f"attention:{self._client_ip()}", ATTENTION_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS)
            if self._rate_limited(client, record=True):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            if not self._admin_read_authorized():
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            LOGGER.info("attention read served")
            self._send_json(HTTPStatus.OK, attention_report(service), send_body=send_body, cache_control="no-store", noindex=True)

        def _handle_attention_action(self) -> None:
            """Plan, Resolve or Reopen one installation or update diagnostic for the operator agent.

            One exact diagnostic per call, an app version for Plan, a closed
            reason list for Resolve and a required note. Reopen undoes only the agent's own resolution. Evidence
            and statistics stay unchanged; the audit has no Admin user and the
            note names the agent.
            """
            reply = lambda status, body: self._send_json(status, body, send_body=True, cache_control="no-store", noindex=True)
            client = (f"attention-action:{self._client_ip()}", ATTENTION_ACTION_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS)
            if self._rate_limited(client, record=True):
                return reply(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"})
            if not self._admin_read_authorized():
                return reply(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"})
            if urlsplit(self.path).query:
                return reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_action"})
            document = self._read_json()
            if document is None:
                return
            action = document.get("action")
            if action == ATTENTION_MODEL_SOURCE_ACTION:
                return self._handle_model_source_action(document, reply)
            spec = ATTENTION_ACTIONS.get(action) if isinstance(action, str) else None
            diagnostic_id = document.get("diagnosticId")
            note = document.get("note")
            resolve = isinstance(action, str) and action.startswith("resolve_")
            plan = isinstance(action, str) and action.startswith("plan_")
            if (
                spec is None
                or set(document) != spec[1]
                or (resolve and (
                    not isinstance(document.get("reason"), str)
                    or document.get("reason") not in ATTENTION_ACTION_REASONS
                ))
                or (plan and (
                    not isinstance(document.get("version"), str)
                    or not re.fullmatch(PLANNED_VERSION_PATTERN, document["version"])
                ))
                or not isinstance(diagnostic_id, str)
                or not re.fullmatch(spec[0], diagnostic_id)
                or not isinstance(note, str)
                or not 1 <= len(note.strip()) <= ATTENTION_ACTION_NOTE_MAX
            ):
                return reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_action"})
            marked_note = ATTENTION_ACTION_NOTE_PREFIX + note.strip()
            try:
                if action == "plan_installation_diagnostic":
                    changed = service.plan_diagnostic(
                        diagnostic_id, planned_version=document["version"], note=marked_note, admin_user_id=None,
                    )
                elif action == "plan_update_diagnostic":
                    changed = service.review_update_diagnostic(
                        diagnostic_id, action="plan", admin_user_id=None,
                        planned_version=document["version"], resolution_note=marked_note,
                    )
                elif action.endswith("_installation_diagnostic"):
                    changed = service.update_diagnostic_lifecycle(
                        diagnostic_id,
                        new_status="RESOLVED" if resolve else "ACTIVE",
                        admin_user_id=None,
                        resolution_reason=document["reason"] if resolve else None,
                        resolution_note=marked_note,
                        reopen_only_note_prefix=None if resolve else ATTENTION_ACTION_NOTE_PREFIX,
                    )
                else:
                    changed = service.review_update_diagnostic(
                        diagnostic_id,
                        action="resolve" if resolve else "reopen",
                        admin_user_id=None,
                        resolution_reason=document["reason"] if resolve else None,
                        resolution_note=marked_note,
                        reopen_only_note_prefix=None if resolve else ATTENTION_ACTION_NOTE_PREFIX,
                    )
            except PermissionError:
                return reply(HTTPStatus.CONFLICT, {"error": "not_agent_resolution"})
            except ValueError:
                return reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_action"})
            except Exception:
                LOGGER.exception("attention action failed")
                return reply(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "action_unavailable"})
            if not changed:
                return reply(HTTPStatus.NOT_FOUND, {"error": "diagnostic_not_found"})
            LOGGER.info("attention action served action=%s", action)
            reply(HTTPStatus.OK, {"status": "planned" if plan else "resolved" if resolve else "reopened", "diagnosticId": diagnostic_id})

        def _handle_model_source_action(self, document: dict[str, Any], reply: Any) -> None:
            """Approve or reject one Garmin code link for the operator agent.

            Same change as Admin Model sources: one audit row, no installation,
            permission or public compatibility change. A decision made by the
            owner or the catalog import is never overwritten.
            """
            mapping_id, status, note = document.get("mappingId"), document.get("status"), document.get("note")
            if (
                set(document) != ATTENTION_MODEL_SOURCE_FIELDS
                or type(mapping_id) is not int
                or not 1 <= mapping_id < 2**63
                or status not in ("APPROVED", "REJECTED")
                or not isinstance(note, str)
                or not 1 <= len(note.strip()) <= ATTENTION_ACTION_NOTE_MAX
            ):
                return reply(HTTPStatus.BAD_REQUEST, {"error": "invalid_action"})
            try:
                changed = service.database.review_identity_mapping(
                    mapping_id, status, ATTENTION_ACTION_NOTE_PREFIX + note.strip(), None,
                    only_note_prefix=ATTENTION_ACTION_NOTE_PREFIX,
                )
            except PermissionError:
                return reply(HTTPStatus.CONFLICT, {"error": "not_agent_decision"})
            except IdentityResolutionError as exc:
                return reply(HTTPStatus.CONFLICT, {"error": exc.code})
            except Exception:
                LOGGER.exception("attention action failed")
                return reply(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "action_unavailable"})
            if not changed:
                return reply(HTTPStatus.NOT_FOUND, {"error": "mapping_not_found"})
            LOGGER.info("attention action served action=%s", ATTENTION_MODEL_SOURCE_ACTION)
            reply(HTTPStatus.OK, {"status": status.lower(), "mappingId": mapping_id})

        def _handle_attention_page(self, raw_page: str, *, send_body: bool) -> None:
            """One Admin GET page, rendered for the read-only agent and returned as text."""
            client = (f"attention-page:{self._client_ip()}", ATTENTION_PAGE_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS)
            if self._rate_limited(client, record=True):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            if not self._admin_read_authorized():
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            page = agent_page(raw_page)
            if page is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "page_not_readable"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            original_path = self.path
            try:
                for _ in range(ATTENTION_PAGE_REDIRECTS + 1):
                    self._agent_capture = {}
                    self.path = page
                    try:
                        self._handle_admin_get(urlsplit(page).path, send_body=True)
                    finally:
                        captured, self._agent_capture = self._agent_capture, None
                    location = captured.get("location") if captured.get("kind") == "redirect" else None
                    next_page = agent_page(location) if location else None
                    if not next_page:
                        break
                    page = next_page
            except Exception:
                LOGGER.exception("attention page read failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "page_unavailable"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            finally:
                self.path = original_path
            if not captured.get("kind"):
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "page_unavailable"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            LOGGER.info("attention page read served path=%s", urlsplit(page).path)
            self._send_json(HTTPStatus.OK, page_view(page, captured), send_body=send_body, cache_control="no-store", noindex=True)

        def _handle_map_event(self) -> None:
            raw = self._intake_body(
                (f"map-event:{self._client_ip()}", MAP_EVENT_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS),
                max_bytes=8 * 1024,
            )
            if raw is None:
                return
            try:
                event, inserted = service.receive_map_event(raw)
            except MapEventValidationError as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": str(exc)},
                    send_body=True,
                    cache_control="no-store",
                )
                return
            except Exception:
                LOGGER.exception("map event storage failed")
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {"error": "map_events_unavailable"},
                    send_body=True,
                    cache_control="no-store",
                )
                return
            self._send_json(
                HTTPStatus.CREATED if inserted else HTTPStatus.OK,
                {
                    "status": "stored" if inserted else "duplicate",
                    "operationId": event["operationId"],
                },
                send_body=True,
                cache_control="no-store",
            )

        def do_DELETE(self) -> None:  # noqa: N802 - stdlib handler API
            request_path = urlsplit(self.path).path
            if request_path == "/compatibility/events":
                self._send_json(
                    HTTPStatus.METHOD_NOT_ALLOWED,
                    {"error": "deletion_not_supported"},
                    send_body=True,
                    cache_control="no-store",
                )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"}, send_body=True, cache_control="no-store")

        def _handle_request(self, *, send_body: bool) -> None:
            request_path = urlsplit(self.path).path
            if request_path == "/internal/attention":
                self._handle_attention(send_body=send_body)
                return
            if request_path == "/internal/operations/report-context":
                if not self._operations_authorized():
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"}, send_body=send_body, cache_control="no-store", noindex=True)
                    return
                try:
                    payload = service.operational_report_context()
                except Exception:
                    LOGGER.exception("operational report context failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "operations_unavailable"}, send_body=send_body, cache_control="no-store", noindex=True)
                    return
                self._send_json(HTTPStatus.OK, payload, send_body=send_body, cache_control="no-store", noindex=True)
                return
            if request_path == "/health":
                self._handle_health(send_body=send_body)
                return
            if request_path in {"/maps/catalog.json", "/maps/catalog-v3.json", "/maps/catalog-v4.json",
                                "/maps/catalog-v5.json", "/maps/catalog-v6.json", "/maps/catalog-v7.json",
                                "/maps/catalog-v8.json"}:
                preview = (_catalog_preview(urlsplit(self.path).query)
                           if request_path in {"/maps/catalog-v6.json", "/maps/catalog-v7.json", "/maps/catalog-v8.json"}
                           else frozenset())
                self._handle_catalog(
                    (lambda: service.catalog_v8_response(preview)) if request_path == "/maps/catalog-v8.json" else
                    (lambda: service.catalog_v7_response(preview)) if request_path == "/maps/catalog-v7.json" else
                    (lambda: service.catalog_v6_response(preview)) if request_path == "/maps/catalog-v6.json" else
                    service.catalog_v5_response if request_path == "/maps/catalog-v5.json" else
                    service.catalog_v4_response if request_path == "/maps/catalog-v4.json" else
                    service.catalog_v3_response if request_path == "/maps/catalog-v3.json" else service.catalog_response,
                    send_body=send_body,
                    unavailable_error="catalog_unavailable",
                    cache_control="no-store",
                )
                return
            if request_path == "/devices/catalog.json":
                self._handle_catalog(
                    service.device_catalog_response,
                    send_body=send_body,
                    unavailable_error="device_catalog_unavailable",
                )
                return
            if request_path == "/devices/installation-policy.json":
                self._handle_catalog(
                    service.installation_policy_response,
                    send_body=send_body,
                    unavailable_error="installation_policy_unavailable",
                    cache_control="no-store",
                )
                return
            if request_path.startswith("/assets/devices/"):
                self._handle_asset(request_path, send_body=send_body)
                return
            if request_path.startswith("/assets/previews/"):
                self._handle_preview_tile(request_path, send_body=send_body)
                return
            if request_path == "/maps/previews/manifest.json":
                self._handle_preview_manifest(send_body=send_body)
                return
            if request_path == "/compatibility/public/top-models.json":
                self._handle_public_statistics(send_body=send_body)
                return
            if request_path == "/compatibility/public/models.json":
                self._handle_public_models(send_body=send_body)
                return
            if request_path == "/internal/compatibility/":
                self._redirect("/admin/installations", send_body=send_body)
                return
            if request_path.startswith("/admin"):
                self._handle_admin_get(request_path, send_body=send_body)
                return
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": "not_found"},
                send_body=send_body,
                cache_control="no-store",
            )

        def _handle_support_report(self) -> None:
            # The trusted-proxy client address is used only for this in-memory
            # limiter; it is never stored with the report.
            client = self._client_ip()
            raw = self._intake_body(
                (f"support-report:{client}", SUPPORT_REPORT_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS),
                (f"support-report-day:{client}", SUPPORT_REPORT_DAILY_LIMIT, SUPPORT_REPORT_DAILY_WINDOW_SECONDS),
                max_bytes=MAX_SUPPORT_REPORT_BYTES,
            )
            if raw is None:
                return
            try:
                report, result = service.receive_support_report(raw)
            except SupportReportValidationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, send_body=True, cache_control="no-store")
                return
            except Exception:
                LOGGER.exception("support report storage failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "support_reports_unavailable"}, send_body=True, cache_control="no-store")
                return
            if result == "conflict":
                self._send_json(HTTPStatus.CONFLICT, {"error": "reference_conflict"}, send_body=True, cache_control="no-store")
                return
            self._send_json(
                HTTPStatus.CREATED if result == "stored" else HTTPStatus.OK,
                {"reference": report["reference"], "status": "stored" if result == "stored" else "duplicate"},
                send_body=True,
                cache_control="no-store",
            )

        def _handle_app_funnel_event(self) -> None:
            raw = self._intake_body(
                (f"app-funnel:{self._client_ip()}", APP_FUNNEL_EVENT_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS),
                max_bytes=MAX_FUNNEL_EVENT_BYTES,
            )
            if raw is None:
                return
            try:
                _, inserted = service.receive_app_funnel_event(raw)
            except FunnelValidationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, send_body=True, cache_control="no-store")
                return
            except Exception:
                LOGGER.exception("app funnel event storage failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "funnel_unavailable"}, send_body=True, cache_control="no-store")
                return
            self._send_json(
                HTTPStatus.CREATED if inserted else HTTPStatus.OK,
                {"status": "stored" if inserted else "duplicate"},
                send_body=True,
                cache_control="no-store",
            )

        def _handle_compatibility_event(self) -> None:
            raw_event = self._intake_body(
                (self._client_ip(), COMPATIBILITY_EVENT_RATE_LIMIT, RATE_LIMIT_WINDOW_SECONDS),
                max_bytes=16_384,
            )
            if raw_event is None:
                return
            # Correlate delivery without retaining device fields or raw payloads.
            event_id, operation_id = _evidence_delivery_ids(raw_event)
            try:
                inserted = service.receive_compatibility_event(raw_event)
            except EvidenceValidationError as exc:
                LOGGER.warning("compatibility intake rejected event=%s operation=%s reason=%s",
                               event_id, operation_id, str(exc))
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, send_body=True, cache_control="no-store")
                return
            except Exception:
                LOGGER.exception("compatibility event storage failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "evidence_unavailable"}, send_body=True, cache_control="no-store")
                return
            LOGGER.info("compatibility intake %s event=%s operation=%s",
                        "stored" if inserted else "duplicate", event_id, operation_id)
            self._send_json(HTTPStatus.CREATED if inserted else HTTPStatus.OK, {"status": "stored" if inserted else "duplicate"}, send_body=True, cache_control="no-store")

        def _handle_admin_get(self, request_path: str, *, send_body: bool) -> None:
            try:
                configured = service.admin_is_configured()
            except Exception:
                LOGGER.exception("admin configuration check failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "admin_unavailable"}, send_body=send_body, cache_control="no-store")
                return
            if request_path == "/admin/setup":
                if configured:
                    self._redirect("/admin/login", send_body=send_body)
                elif not service.admin_bootstrap_secret:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "admin_bootstrap_not_configured"}, send_body=send_body, cache_control="no-store")
                else:
                    self._send_admin_html(setup_page(), send_body=send_body)
                return
            # Admin JSON under /admin/api/ answers 401, never a login redirect.
            api_request = request_path.startswith("/admin/api/")
            if not configured:
                if api_request:
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"}, send_body=send_body,
                                    cache_control="no-store", noindex=True)
                    return
                self._redirect("/admin/setup", send_body=send_body)
                return
            if request_path == "/admin/login":
                self._send_admin_html(login_page(), send_body=send_body)
                return
            if self._agent_capture is not None:
                # Read-only agent render: a synthetic session that matches no
                # stored one and an empty CSRF token, so no rendered form can
                # be submitted and no cookie is read or cleared.
                self._handle_admin_page(request_path, dict(AGENT_SESSION), "", api_request, send_body=send_body)
                return
            session_token = self._session_cookie()
            try:
                session = service.admin_session(session_token)
                csrf_token = self._csrf_cookie()
                csrf_ok = bool(session and csrf_token and service.csrf_valid(session, csrf_token))
                if session and not csrf_ok:
                    service.logout_admin(session_token)
            except Exception:
                LOGGER.exception("admin session check failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "admin_unavailable"}, send_body=send_body, cache_control="no-store")
                return
            if api_request and not (session and csrf_ok):
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unauthorized"}, send_body=send_body,
                                cache_control="no-store", noindex=True)
                return
            if not session:
                self._redirect("/admin/login", send_body=send_body, clear_cookie=bool(session_token))
                return
            if not csrf_ok:
                self._redirect("/admin/login", send_body=send_body, clear_cookie=True)
                return
            self._handle_admin_page(request_path, session, csrf_token, api_request, send_body=send_body)

        def _handle_admin_page(
            self, request_path: str, session: dict[str, Any], csrf_token: str, api_request: bool, *, send_body: bool,
        ) -> None:
            """Admin GET routes after authentication (owner session or read-only agent)."""
            if request_path in {"/admin/api/umami", "/admin/api/umami/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                period = self._admin_period(query, "7d")
                time_zone = query.get("timeZone", [self._cookie_value("terento_admin_tz") or "UTC"])[-1]
                last = query.get("last", [""])[-1] == "1"
                self._send_json(HTTPStatus.OK, service.website_stats(period, _admin_time_zone(time_zone), last=last),
                                send_body=send_body, cache_control="no-store", noindex=True)
                return
            if request_path in {"/admin/api/gsc", "/admin/api/gsc/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                # Its own period, never the shared Admin period cookie.
                self._send_json(HTTPStatus.OK, service.search_console(query.get("period", [""])[-1]),
                                send_body=send_body, cache_control="no-store", noindex=True)
                return
            if request_path in {"/admin/api/app-store", "/admin/api/app-store/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                # Its own period, never the shared Admin period cookie.
                self._send_json(HTTPStatus.OK, service.app_store(query.get("period", [""])[-1]),
                                send_body=send_body, cache_control="no-store", noindex=True)
                return
            if request_path in {"/admin/website-stats", "/admin/website-stats/"}:
                # Renamed Web visits (owner 2026-11-14); old links still work.
                query = urlsplit(self.path).query
                self._redirect("/admin/web-visits" + (f"?{query}" if query else ""), send_body=send_body)
                return
            if request_path in {"/admin/web-visits", "/admin/web-visits/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                view = query.get("view", ["website"])[-1]
                # Google Search and App Store have their own periods, never the
                # shared Admin period cookie.
                period = (query.get("period", [""])[-1] if view in {"google", "app-store"}
                          else self._admin_period(query, "7d"))
                time_zone = query.get("timeZone", [self._cookie_value("terento_admin_tz") or "UTC"])[-1]
                self._send_admin_html(website_stats_page(session, csrf_token, period=period, view=view,
                                                         time_zone=_admin_time_zone(time_zone)), send_body=send_body)
                return
            map_assets = {"leaflet-1.9.4.js": "text/javascript", "leaflet-1.9.4.css": "text/css", "coverage-map-v1.js": "text/javascript", "coverage-map-v1.css": "text/css"}
            asset_name = request_path.removeprefix("/admin/map-assets/")
            # Content-versioned names: a changed stylesheet or world map is a new URL.
            versioned_assets = {ADMIN_STYLESHEET_PATH: (ADMIN_STYLES, "text/css; charset=utf-8"),
                                WORLD_MAP_SCRIPT_PATH: (WORLD_MAP_SCRIPT, "text/javascript; charset=utf-8"),
                                VISITS_MAP_PATH: (VISITS_MAP_SVG, "image/svg+xml; charset=utf-8")}
            if request_path in versioned_assets or (request_path.startswith("/admin/map-assets/") and asset_name in map_assets):
                if request_path in versioned_assets:
                    text, content_type = versioned_assets[request_path]
                    body, cache_control = text.encode("utf-8"), "private, max-age=31536000, immutable"
                else:
                    body = (Path(__file__).parent / "static" / "map" / asset_name).read_bytes()
                    content_type, cache_control = map_assets[asset_name], "private, max-age=86400"
                self.send_response(HTTPStatus.OK)
                self._common_headers(content_type=content_type, content_length=len(body), cache_control=cache_control)
                self.send_header("X-Robots-Tag", "noindex, nofollow")
                self.end_headers()
                if send_body:
                    self.wfile.write(body)
                return
            if request_path in {"/admin/providers.json", "/admin/providers.json/"}:
                try:
                    payload = service.admin_providers()
                except Exception:
                    LOGGER.exception("admin provider API failed")
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"error": "providers_unavailable"},
                        send_body=send_body,
                        cache_control="no-store",
                        noindex=True,
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    payload,
                    send_body=send_body,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            if request_path in {"/admin/inventory-metrics.json", "/admin/inventory-metrics.json/"}:
                try:
                    models = service.database.inventory_metrics_distribution()
                except Exception:
                    LOGGER.exception("admin inventory metrics failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "inventory_metrics_unavailable"},
                                    send_body=send_body, cache_control="no-store", noindex=True)
                    return
                self._send_json(HTTPStatus.OK, {
                    "schemaVersion": 1,
                    "population": "non-local installation reports with inventoryMetrics; diagnostics only, never counts",
                    "models": models,
                }, send_body=send_body, cache_control="no-store", noindex=True)
                return
            if request_path in {"/admin/app-funnel.json", "/admin/app-funnel.json/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                try:
                    payload = service.app_funnel({key: values[-1] for key, values in query.items()})
                except FunnelValidationError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)}, send_body=send_body,
                                    cache_control="no-store", noindex=True)
                    return
                except Exception:
                    LOGGER.exception("admin app funnel failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "app_funnel_unavailable"},
                                    send_body=send_body, cache_control="no-store", noindex=True)
                    return
                self._send_json(HTTPStatus.OK, payload, send_body=send_body, cache_control="no-store", noindex=True)
                return
            if request_path in {"/admin/map-statistics.json", "/admin/map-statistics.json/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                filters = {key: values[-1] for key, values in query.items()}
                try:
                    payload = service.map_statistics(filters)
                except MapEventValidationError as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": str(exc)},
                        send_body=send_body,
                        cache_control="no-store",
                        noindex=True,
                    )
                    return
                except Exception:
                    LOGGER.exception("admin map statistics failed")
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"error": "map_statistics_unavailable"},
                        send_body=send_body,
                        cache_control="no-store",
                        noindex=True,
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    payload,
                    send_body=send_body,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            provider_json_match = re.fullmatch(
                r"/admin/providers/([a-z0-9][a-z0-9._-]{0,159})\.json",
                request_path,
            )
            if provider_json_match:
                provider_id = provider_json_match.group(1)
                try:
                    payload = service.admin_provider_detail(provider_id)
                except Exception:
                    LOGGER.exception("admin provider detail API failed")
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"error": "provider_unavailable"},
                        send_body=send_body,
                        cache_control="no-store",
                        noindex=True,
                    )
                    return
                if payload is None:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "provider_not_found"},
                        send_body=send_body,
                        cache_control="no-store",
                        noindex=True,
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    payload,
                    send_body=send_body,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            provider_match = re.fullmatch(
                r"/admin/providers/([a-z0-9][a-z0-9._-]{0,159})/(health|runs|audit)",
                request_path,
            )
            if provider_match:
                provider_id, resource = provider_match.groups()
                try:
                    payload = (
                        service.provider_health(provider_id)
                        if resource == "health"
                        else service.provider_runs(provider_id)
                        if resource == "runs"
                        else service.provider_audit(provider_id)
                    )
                except Exception:
                    LOGGER.exception("admin provider detail API failed")
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"error": "provider_unavailable"},
                        send_body=send_body,
                        cache_control="no-store",
                        noindex=True,
                    )
                    return
                if payload is None:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "provider_not_found"},
                        send_body=send_body,
                        cache_control="no-store",
                        noindex=True,
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    payload,
                    send_body=send_body,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            if request_path in {"/admin", "/admin/"}:
                # Only the Dashboard shows Needs attention; other pages no
                # longer pay for the review summary query (ADM-27).
                try:
                    session = {**session, "admin_review_summary": service.admin_review_summary()}
                except Exception:
                    LOGGER.exception("admin review summary failed")
                    session = {**session, "admin_review_summary": {
                        "available": False,
                        "installationIssues": None,
                        "plannedFixes": None,
                        "githubIssuesInProgress": None,
                        "identityPending": None,
                        "readyToPublish": None,
                        "missingDiagnostics": None,
                        "pendingReviewTasks": None,
                        "total": None,
                    }}
            if request_path in {"/admin/review/missing-reports", "/admin/review/missing-reports/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                try:
                    offset = int(query.get("offset", ["0"])[-1] or 0)
                    if offset < 0:
                        raise ValueError("invalid_offset")
                except ValueError:
                    self._send_admin_error(HTTPStatus.BAD_REQUEST, "This page link is not valid.", session, csrf_token, send_body=send_body)
                    return
                try:
                    payload = service.database.missing_diagnostic_failures(limit=50, offset=offset)
                except Exception:
                    LOGGER.exception("missing report list failed")
                    payload = None
                self._send_admin_html(missing_reports_page(
                    payload, session, csrf_token,
                    review_action=query.get("reviewAction", [""])[-1],
                    review_event_id=query.get("eventId", [""])[-1],
                ), send_body=send_body)
                return
            if request_path.rstrip("/") in {"/admin/review/github-issues", PLANNED_FIXES_PATH}:
                planned = request_path.rstrip("/") == PLANNED_FIXES_PATH
                try:
                    payload = service.admin_devices()
                    body = github_issue_queue_page(
                        service.database.planned_installation_details() if planned
                        else service.compatibility_issue_queue_operations(),
                        payload.get("devices", []),
                        session,
                        csrf_token,
                        update_diagnostics=service.update_issue_queue_diagnostics(planned=planned),
                        planned=planned,
                    )
                except Exception:
                    LOGGER.exception("review queue failed planned=%s", planned)
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "The planned fixes could not be loaded." if planned else "The GitHub issue list could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/review/identity", "/admin/review/identity/"}:
                # Read-only reuse: the identities Installations marks pending,
                # their active operations and the catalog for the picker.
                identity_devices: list[dict[str, Any]] = []
                try:
                    identity_devices = service.admin_devices().get("devices", [])
                    summary = service.compatibility_diagnostic_summary()
                    identities = sorted(
                        key.removeprefix("identity:") for key, values in summary.items()
                        if key.startswith("identity:") and int(values.get("identity_pending") or 0) > 0
                    )
                    # One query for every pending identity (no per-identity reads).
                    pending_operations: list[dict[str, Any]] | None = (
                        service.compatibility_identity_details("ACTIVE", identity=identities) if identities else []
                    )
                except Exception:
                    LOGGER.exception("identity review queue failed")
                    pending_operations = None
                try:
                    web_results: list[dict[str, Any]] | None = service.database.web_installer_identity_review()
                except Exception:
                    LOGGER.exception("identity review web installs failed")
                    web_results = None
                try:
                    identity_conflicts: list[dict[str, Any]] | None = service.database.identity_assignment_conflicts()
                except Exception:
                    LOGGER.exception("identity review conflicts failed")
                    identity_conflicts = None
                self._send_admin_html(identity_review_page(
                    pending_operations, session, csrf_token, identity_devices=identity_devices,
                    web_results=web_results, conflicts=identity_conflicts,
                ), send_body=send_body)
                return
            if request_path in {"/admin/support-reports", "/admin/support-reports/"}:
                from .support_report_admin import SUPPORT_REPORT_PAGE_SIZE, support_reports_page
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                status = (query.get("status", ["open"])[-1] or "open").strip().lower()
                try:
                    offset = int(query.get("offset", ["0"])[-1] or 0)
                    if offset < 0 or status not in {"open", "handled"}:
                        raise ValueError("invalid_support_report_filter")
                except ValueError:
                    self._send_admin_error(HTTPStatus.BAD_REQUEST, "This page link is not valid.", session, csrf_token, send_body=send_body)
                    return
                try:
                    payload = service.database.support_reports(
                        status=status.upper(), limit=SUPPORT_REPORT_PAGE_SIZE, offset=offset,
                    )
                except Exception:
                    LOGGER.exception("support report list failed")
                    payload = None
                self._send_admin_html(
                    support_reports_page(payload, session, csrf_token, status=status.upper()),
                    send_body=send_body,
                )
                return
            support_match = re.fullmatch(r"/admin/support-reports/([^/]+)/?", request_path)
            if support_match:
                from .support_report_admin import support_report_detail_page
                reference = normalise_reference(support_match[1])
                if reference is None:
                    self._send_admin_error(HTTPStatus.BAD_REQUEST, "This support report link is not valid.", session, csrf_token, send_body=send_body)
                    return
                try:
                    detail = service.database.support_report_detail(reference)
                except Exception:
                    LOGGER.exception("support report detail failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "This support report could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                if detail is None:
                    self._send_admin_error(HTTPStatus.NOT_FOUND, "This support report does not exist.", session, csrf_token, send_body=send_body)
                    return
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                self._send_admin_html(support_report_detail_page(
                    detail, session, csrf_token, action=query.get("action", [""])[-1],
                ), send_body=send_body)
                return
            if request_path in {"/admin/test-data", "/admin/test-data/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                try:
                    body = local_test_data_page(
                        service.local_test_data(),
                        session,
                        csrf_token,
                        success=(
                            "Local test telemetry deleted."
                            if query.get("purged", [""])[-1] == "1" else None
                        ),
                    )
                except Exception:
                    LOGGER.exception("admin local test data page failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Local test data could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/providers", "/admin/providers/"}:
                try:
                    body = providers_page(service.admin_providers(), session, csrf_token)
                except Exception:
                    LOGGER.exception("admin provider page failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Providers could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/map-statistics", "/admin/map-statistics/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                selected_filters = {
                    key: values[-1]
                    for key, values in query.items()
                    if values and values[-1]
                }
                try:
                    statistics = service.map_statistics(selected_filters)
                    provider_payload = service.admin_providers()
                    body = map_statistics_page(
                        statistics,
                        provider_payload.get("providers", []),
                        session,
                        csrf_token,
                        selected_filters=selected_filters,
                    )
                except MapEventValidationError as exc:
                    self._send_admin_error(HTTPStatus.BAD_REQUEST, "This link is not valid.", session, csrf_token, send_body=send_body)
                    return
                except Exception:
                    LOGGER.exception("admin map statistics page failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Map statistics could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path == "/admin/update-diagnostics":
                from .update_diagnostics import load_update_diagnostics, update_diagnostics_page
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                try:
                    offset = int(query.get('offset', ['0'])[-1])
                    if offset < 0: raise ValueError('invalid_offset')
                    data = load_update_diagnostics(service.database,
                        event_id=query.get('eventId', [''])[-1],
                        diagnostic_id=query.get('diagnosticId', [''])[-1],
                        outcome=query.get('outcome', [''])[-1], offset=offset,
                        device_id=query.get('deviceId',[''])[-1], lifecycle=query.get('lifecycle',[''])[-1])
                    self._send_admin_html(update_diagnostics_page(data, session, csrf_token), send_body=send_body)
                except ValueError:
                    self._send_admin_error(HTTPStatus.BAD_REQUEST, "This update report link is not valid.", session, csrf_token, send_body=send_body)
                except Exception:
                    LOGGER.exception("update diagnostics unavailable")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Update reports could not be loaded.", session, csrf_token, send_body=send_body)
                return
            recheck_match = re.fullmatch(r"/admin/providers/([a-z0-9][a-z0-9._-]{0,159})/rechecks", request_path)
            if recheck_match:
                from .provider_rechecks import jobs
                try:
                    recheck_jobs = jobs(service.database, recheck_match[1])
                except Exception:
                    LOGGER.exception("provider recheck status failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "provider_rechecks_unavailable"}, send_body=send_body, cache_control="no-store", noindex=True)
                    return
                self._send_json(HTTPStatus.OK, {"jobs": _format_json_value(recheck_jobs)}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            provider_page_match = re.fullmatch(
                r"/admin/providers/([a-z0-9][a-z0-9._-]{0,159})",
                request_path,
            )
            if provider_page_match:
                provider_id = provider_page_match.group(1)
                try:
                    detail = service.admin_provider_detail(provider_id)
                    if detail is None:
                        self._send_admin_error(HTTPStatus.NOT_FOUND, "This provider does not exist.", session, csrf_token, send_body=send_body)
                        return
                    runs_payload = service.provider_runs(provider_id) or {}
                    audits = service.database.audit_rows(provider_id)
                    service.attach_provider_previews(detail, provider_id)
                    body = provider_detail_page(
                        detail,
                        runs_payload.get("runs", []),
                        audits,
                        session,
                        csrf_token,
                    )
                except Exception:
                    LOGGER.exception("admin provider detail page failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "This provider could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/diagnostics", "/admin/diagnostics/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                identity = query.get("identity", [""])[0].strip()
                canonical_device_id = query.get("canonical_device_id", [""])[0].strip()
                unresolved_only = query.get("identity_scope", [""])[0].strip() == "unresolved"
                if not identity:
                    self._redirect("/admin/installations", send_body=send_body)
                    return
                try:
                    statistics = service.compatibility_statistics()
                    identity_devices = service.admin_devices().get("devices", [])
                    if not canonical_device_id and not unresolved_only:
                        matching_statistic = next((
                            row for row in statistics
                            if str(row.get("compatibility_identity") or row.get("model") or "").strip() == identity
                            and row.get("canonical_device_model_id")
                        ), None)
                        canonical_device_id = str(
                            (matching_statistic or {}).get("canonical_device_model_id") or ""
                        )
                    if canonical_device_id:
                        state = query.get("state", [""])[0].strip()
                        if state not in {"", "all", "succeeded", "failed", "open", "resolved-errors"}:
                            state = ""
                        target = f"/admin/devices/{canonical_device_id}?from=installations"
                        if state:
                            target += f"&state={state}"
                        self._redirect(target + "#installations", send_body=send_body)
                        return
                    operations, resolved_operations = service.compatibility_identity_history(identity=identity)
                    body = diagnostics_page(
                        statistics,
                        session,
                        csrf_token,
                        identity=identity,
                        open_problem_count=service.installation_problem_count(f"identity:{identity}"),
                        operations=operations,
                        resolved_operations=resolved_operations,
                        identity_devices=identity_devices,
                        canonical_device_model_id=canonical_device_id,
                        unresolved_only=unresolved_only,
                    )
                except Exception:
                    LOGGER.exception("compatibility diagnostics failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Installation details could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/installations", "/admin/installations/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                source = (query.get("source") or ["all"])[-1]
                source = source if source in {"all", "app", "appstore", "web"} else "all"
                # App and App Store take their own part of open problems and
                # watch-not-reported installs (owner request 2026-10-30).
                distribution = source if source in APP_DISTRIBUTIONS else None
                try:
                    body = dashboard_page(
                        service.compatibility_statistics(), session, csrf_token,
                        diagnostic_summary=service.compatibility_diagnostic_summary(distribution),
                        public_stats_enabled=service.public_compatibility_stats_enabled,
                        identity_devices=service.admin_devices().get("devices", []),
                        web_rows=service.database.web_installer_installation_rows(),
                        unreported_app=(service.database.app_installs_without_model_report(distribution=distribution)
                                        if distribution else service.database.app_installs_without_model_report()),
                        source=source,
                    )
                except Exception:
                    LOGGER.exception("compatibility statistics failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Installations could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/system-health", "/admin/system-health/"}:
                try:
                    body = system_health_page(
                        service.operational_health(), session, csrf_token,
                    )
                except Exception:
                    LOGGER.exception("system health page failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Health could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin", "/admin/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                period = self._admin_period(query, "24h")
                time_zone = query.get("timeZone", [self._cookie_value("terento_admin_tz") or "UTC"])[-1]
                try:
                    body = overview_page(
                        service.admin_overview(period, time_zone),
                        session,
                        csrf_token,
                        review_action=query.get("reviewAction", [""])[-1],
                        review_event_id=query.get("eventId", [""])[-1],
                    )
                except Exception:
                    LOGGER.exception("admin overview failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "The Dashboard could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path == "/admin/web-installer.csv":
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                period = self._admin_period(query, "7d", shared=False)
                time_zone = query.get("timeZone", [self._cookie_value("terento_admin_tz") or "UTC"])[-1]
                try:
                    body, file_name = service.web_installer_export({"period": period, "timeZone": time_zone})
                except Exception:
                    LOGGER.exception("admin web installer export failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "The export could not be created.", session, csrf_token, send_body=send_body)
                    return
                self.send_response(HTTPStatus.OK)
                self._common_headers(cache_control="no-store", content_type="text/csv; charset=utf-8", content_length=len(body))
                self.send_header("Content-Disposition", f'attachment; filename="{file_name}"')
                self.send_header("X-Robots-Tag", "noindex, nofollow")
                self.end_headers()
                if send_body:
                    self.wfile.write(body)
                return
            if request_path in {"/admin/web-installer", "/admin/web-installer/", "/admin/web-installer.json"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                period = self._admin_period(query, "7d")
                time_zone = query.get("timeZone", [self._cookie_value("terento_admin_tz") or "UTC"])[-1]
                try:
                    data = service.web_installer({"period": period, "timeZone": time_zone})
                except Exception:
                    LOGGER.exception("admin web installer failed")
                    data = None
                if request_path.endswith(".json"):
                    if data is None:
                        self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "web_installer_unavailable"},
                                        send_body=send_body, cache_control="no-store", noindex=True)
                    else:
                        self._send_json(HTTPStatus.OK, data,
                                        send_body=send_body, cache_control="no-store", noindex=True)
                    return
                self._send_admin_html(web_installer_page(data, session, csrf_token, period=period, time_zone=(data or {}).get("timeZone", time_zone)), send_body=send_body)
                return
            if request_path in {"/admin/first-run", "/admin/first-run/"}:
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                period = self._admin_period(query, "24h")
                time_zone = query.get("timeZone", [self._cookie_value("terento_admin_tz") or "UTC"])[-1]
                try:
                    funnel = service.app_funnel({"period": period, "timeZone": time_zone})
                except Exception:
                    LOGGER.exception("admin first run failed")
                    funnel = {"available": False}
                body = first_run_page(funnel, session, csrf_token, period=period,
                                      time_zone=str(funnel.get("timeZone") or "UTC"))
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path == "/admin/device-identification":
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                try:
                    payload = service.admin_devices()
                    body = device_identification_page(
                        payload.get("devices", []), session, csrf_token,
                        device_id=query.get("device", [""])[-1], query=query.get("q", [""])[-1],
                    )
                except Exception:
                    LOGGER.exception("model sources page failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Model sources could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path == "/admin/devices/identity-audit.json":
                try:
                    audit = service.database.identity_assignment_audit()
                except Exception:
                    LOGGER.exception("identity assignment audit failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "identity_audit_unavailable"}, send_body=send_body, cache_control="no-store", noindex=True)
                    return
                self._send_json(HTTPStatus.OK, audit, send_body=send_body, cache_control="no-store", noindex=True)
                return
            if request_path.startswith("/admin/devices/") and request_path != "/admin/devices/":
                device_id = unquote(request_path.removeprefix("/admin/devices/")).strip()
                if not device_id or "/" in device_id:
                    self._send_admin_error(HTTPStatus.NOT_FOUND, "This admin page does not exist.", session, csrf_token, send_body=send_body)
                    return
                try:
                    payload = service.admin_devices()
                    device = next(
                        (item for item in payload.get("devices", []) if str(item.get("id")) == device_id),
                        None,
                    )
                    if device is None:
                        self._send_admin_error(HTTPStatus.NOT_FOUND, "This device does not exist.", session, csrf_token, send_body=send_body)
                        return
                    query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                    origin = query.get("from", ["devices"])[0]
                    from .update_diagnostics import load_update_diagnostics
                    try:
                        update_history = load_update_diagnostics(service.database, device_id=device_id,
                            outcome=query.get('updateOutcome',[''])[-1], offset=int(query.get('updateOffset',['0'])[-1]),
                            lifecycle=query.get('updateLifecycle',[''])[-1])
                    except ValueError:
                        self._send_admin_error(HTTPStatus.BAD_REQUEST, "This update report link is not valid.", session, csrf_token, send_body=send_body)
                        return
                    device['update_statistics'] = update_history['summary']
                    operations, resolved_operations = service.compatibility_identity_history(device_id=device_id)
                    body = device_detail_page(
                        device, session, csrf_token,
                        update_history=update_history,
                        open_problem_count=service.installation_problem_count(f"canonical:{device_id}"),
                        operations=operations,
                        resolved_operations=resolved_operations,
                        identity_devices=payload.get("devices", []),
                        origin="installations" if origin == "installations" else "devices",
                        requested_state=query.get("state", [""])[0].strip() or None,
                        web_results=service.database.web_installer_device_results(device_id),
                    )
                except Exception:
                    LOGGER.exception("admin device detail failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "This device could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/devices", "/admin/devices/"}:
                try:
                    rows, sync = service.database.admin_device_snapshot()
                    body = devices_page(rows, sync, session, csrf_token)
                except Exception:
                    LOGGER.exception("admin device catalog failed")
                    self._send_admin_error(HTTPStatus.SERVICE_UNAVAILABLE, "Devices could not be loaded.", session, csrf_token, send_body=send_body)
                    return
                self._send_admin_html(body, send_body=send_body)
                return
            if request_path in {"/admin/devices.json", "/admin/devices.json/"}:
                try:
                    self._send_json(HTTPStatus.OK, service.admin_devices(), send_body=send_body, cache_control="no-store")
                except Exception:
                    LOGGER.exception("admin device API failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "admin_devices_unavailable"}, send_body=send_body, cache_control="no-store")
                return
            if request_path in {"/admin/glossary", "/admin/glossary/"}:
                # The Glossary page was removed (owner decision 2026-10-06);
                # old bookmarks land on the Dashboard behind the normal gate.
                self._redirect("/admin", send_body=send_body)
                return
            if request_path == "/admin/account":
                self._send_admin_html(account_page(session, csrf_token), send_body=send_body)
                return
            self._send_admin_error(HTTPStatus.NOT_FOUND, "This admin page does not exist.", session, csrf_token, send_body=send_body)

        def _handle_provider_post(self, request_path: str) -> None:
            match = re.fullmatch(
                r"/admin/providers/([a-z0-9][a-z0-9._-]{0,159})/(state|check|collect|retire|rechecks|health-schedule|downloads|previews)",
                request_path,
            )
            if not match:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "not_found"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            provider_id, action = match.groups()
            session_token = self._session_cookie()
            session = service.admin_session(session_token)
            if not session:
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {"error": "admin_session_required"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            body = self._read_json(allow_empty=action in {"check", "collect", "retire"})
            if body is None:
                return
            csrf_token = (
                self.headers.get("X-CSRF-Token")
                or body.pop("csrfToken", None)
                or body.pop("csrf_token", None)
            )
            if not csrf_token or not service.csrf_valid(session, csrf_token):
                self._send_json(
                    HTTPStatus.FORBIDDEN,
                    {"error": "csrf_or_session_invalid"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            rate_key = f"admin-provider:{action}:{provider_id}:{self._client_ip()}"
            if action in {"check", "collect"} and self._rate_limited(
                (rate_key, 5, 60), record=True
            ):
                self._send_json(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    {"error": "rate_limited"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            request_id = self._request_id()
            try:
                if action == "state":
                    if not set(body).issubset({"status", "reason"}) or "status" not in body or not isinstance(body.get("status"), str):
                        raise ValueError("invalid_provider_status")
                    reason = body.get("reason")
                    if reason is not None and (not isinstance(reason, str) or len(reason.strip()) > 500):
                        raise ValueError("invalid_provider_reason")
                    result = service.set_provider_status(
                        provider_id,
                        body["status"].upper(),
                        admin_user_id=int(session["id"]),
                        request_id=request_id,
                        reason=reason.strip() if isinstance(reason, str) and reason.strip() else None,
                    )
                    if result is None:
                        raise LookupError("provider_not_found")
                elif action == "health-schedule":
                    if set(body) != {"intervalHours"}:
                        raise ValueError("invalid_health_interval")
                    result = service.database.set_provider_health_interval(provider_id,
                        body["intervalHours"], int(session["id"]), request_id)
                elif action == "previews":
                    from .map_preview.store import PreviewDatabase
                    if set(body) != {"enabled"} or type(body["enabled"]) is not bool:
                        raise ValueError("invalid_preview_control")
                    result = PreviewDatabase(service.database).set_preview_enabled(
                        provider_id, body["enabled"], int(session["id"]), request_id)
                    service._preview_manifest_generation += 1
                elif action == "downloads":
                    if set(body) != {"packageId", "enabled", "reason"}:
                        raise ValueError("invalid_package_download_control")
                    result = service.database.set_package_downloads(provider_id,
                        body["packageId"], body["enabled"], body["reason"], int(session["id"]), request_id)
                elif action == "rechecks":
                    from .provider_rechecks import enqueue
                    if set(body) - {"packageId"} or (body.get("packageId") is not None and (not isinstance(body["packageId"], str) or not body["packageId"].strip() or len(body["packageId"]) > 160)):
                        raise ValueError("invalid_recheck_payload")
                    result = enqueue(service.database, provider_id, body.get("packageId"), int(session["id"]))
                elif action == "check":
                    if body:
                        raise ValueError("invalid_check_payload")
                    result = service.check_provider(
                        provider_id,
                        admin_user_id=int(session["id"]),
                        request_id=request_id,
                    )
                elif action == "retire":
                    if set(body) - {"reason"}:
                        raise ValueError("invalid_retire_payload")
                    reason = body.get("reason")
                    if reason is not None and (not isinstance(reason, str) or len(reason.strip()) > 500):
                        raise ValueError("invalid_provider_reason")
                    result = service.set_provider_status(
                        provider_id,
                        "RETIRED",
                        admin_user_id=int(session["id"]),
                        request_id=request_id,
                        reason=reason.strip() if isinstance(reason, str) and reason.strip() else None,
                    )
                    if result is None:
                        raise LookupError("provider_not_found")
                else:
                    if body:
                        raise ValueError("invalid_collect_payload")
                    result = service.collect_provider(
                        provider_id,
                        admin_user_id=int(session["id"]),
                        request_id=request_id,
                    )
            except ProviderActivationBlocked as exc:
                self._send_json(
                    HTTPStatus.CONFLICT,
                    {
                        "error": "provider_activation_blocked",
                        "activationGate": exc.gate,
                    },
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            except LookupError as exc:
                self._send_json(
                    HTTPStatus.CONFLICT if str(exc) == "provider_retired" else HTTPStatus.NOT_FOUND,
                    {"error": str(exc)},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            except ValueError as exc:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": str(exc)},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            except Exception:
                LOGGER.exception("admin provider action failed")
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {"error": "provider_action_unavailable"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"status": "ok", "result": result},
                send_body=True,
                cache_control="no-store",
                noindex=True,
            )

        def _handle_admin_post(self, request_path: str) -> None:
            form = self._read_form()
            if form is None:
                return
            if request_path == "/admin/setup":
                self._admin_setup(form)
                return
            if request_path == "/admin/login":
                self._admin_login(form)
                return
            session_token = self._session_cookie()
            session = service.admin_session(session_token)
            csrf_token = form.get("csrf_token")
            if not session or not service.csrf_valid(session, csrf_token):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "csrf_or_session_invalid"}, send_body=True, cache_control="no-store")
                return
            if request_path == "/admin/logout":
                service.logout_admin(session_token)
                self._redirect("/admin/login", send_body=True, clear_cookie=True)
                return
            if request_path == "/admin/test-data/purge":
                if form.get("confirmation", "") != "DELETE":
                    try:
                        body = local_test_data_page(
                            service.local_test_data(),
                            session,
                            self._csrf_cookie() or "",
                            error="Type DELETE to confirm.",
                        )
                        self._send_admin_html(body, send_body=True, status=HTTPStatus.BAD_REQUEST)
                    except Exception:
                        LOGGER.exception("admin local test data validation failed")
                        self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_purge_confirmation"}, send_body=True, cache_control="no-store")
                    return
                try:
                    service.purge_local_test_data(
                        admin_user_id=int(session["id"]),
                        request_id=self._request_id(),
                    )
                except Exception:
                    LOGGER.exception("admin local test data purge failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "local_test_data_purge_unavailable"}, send_body=True, cache_control="no-store")
                    return
                self._redirect("/admin/test-data?purged=1", send_body=True)
                return
            if request_path in {
                "/admin/support-reports/handle",
                "/admin/support-reports/reopen",
                "/admin/support-reports/issue",
            }:
                action = request_path.rsplit("/", 1)[-1]
                reference = normalise_reference(form.get("reference", ""))
                try:
                    if reference is None:
                        raise ValueError("invalid_support_report_reference")
                    issue = (
                        _normalise_github_issue_reference(form.get("linked_github_issue", ""))
                        if action == "issue" else None
                    )
                    changed = service.database.review_support_report(
                        reference,
                        action=action,
                        admin_user_id=int(session["id"]),
                        note=normalise_admin_note(form.get("note")) if action != "issue" else None,
                        linked_github_issue=issue,
                        request_id=self._request_id(),
                    )
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_support_report_review"}, send_body=True, cache_control="no-store")
                    return
                except Exception:
                    LOGGER.exception("support report review failed")
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "support_report_review_unavailable"}, send_body=True, cache_control="no-store")
                    return
                if not changed:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "support_report_not_found"}, send_body=True, cache_control="no-store")
                    return
                notice = {"handle": "handled", "reopen": "reopened"}.get(action) or ("linked" if issue else "unlinked")
                self._redirect(
                    f"/admin/support-reports/{quote(reference, safe='')}?action={notice}",
                    send_body=True,
                )
                return
            if request_path in {
                "/admin/review/missing-diagnostics/dismiss",
                "/admin/review/missing-diagnostics/undo",
            }:
                is_dismiss = request_path.endswith("/dismiss")
                try:
                    event_id = str(UUID(form.get("event_id", "").strip()))
                    changed = service.set_missing_diagnostic_review(
                        event_id,
                        status="DISMISSED" if is_dismiss else "OPEN",
                        admin_user_id=int(session["id"]),
                        note=form.get("note", "").strip() or None,
                        request_id=self._request_id(),
                    )
                    if not changed:
                        self._send_json(
                            HTTPStatus.NOT_FOUND,
                            {"error": "missing_diagnostic_review_not_found"},
                            send_body=True,
                            cache_control="no-store",
                        )
                        return
                except ValueError:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid_missing_diagnostic_review"},
                        send_body=True,
                        cache_control="no-store",
                    )
                    return
                except Exception:
                    LOGGER.exception("missing diagnostic review mutation failed")
                    self._send_json(
                        HTTPStatus.SERVICE_UNAVAILABLE,
                        {"error": "missing_diagnostic_review_unavailable"},
                        send_body=True,
                        cache_control="no-store",
                    )
                    return
                action = "dismissed" if is_dismiss else "reopened"
                # The full list is the primary home of these tasks; the
                # Dashboard keeps accepting the notice for compatibility.
                base = (
                    "/admin/review/missing-reports"
                    if form.get("return_to", "").strip() == "/admin/review/missing-reports"
                    else "/admin"
                )
                self._redirect(
                    f"{base}?reviewAction={action}&eventId={quote(event_id, safe='')}",
                    send_body=True,
                )
                return
            if request_path == "/admin/account":
                try:
                    updated = service.update_admin_account(
                        session,
                        form.get("username", ""),
                        form.get("current_password", ""),
                        form.get("new_password", ""),
                        form.get("new_password_confirmation", ""),
                        session_token,
                    )
                except AdminValidationError as exc:
                    body = account_page(session, self._csrf_cookie() or "", error=str(exc))
                    self._send_admin_html(body, send_body=True, status=HTTPStatus.BAD_REQUEST)
                    return
                body = account_page(updated, self._csrf_cookie() or "", success="Account details updated.")
                self._send_admin_html(body, send_body=True)
                return
            if request_path in {"/admin/devices/support", "/admin/devices/authorization"}:
                try:
                    device_id = form.get("device_id", "").strip()
                    support_status = form.get("support_status", "").strip().upper()
                    if not device_id or support_status not in {"SUPPORTED", "UNSUPPORTED", "NOT_EVALUATED"}:
                        raise ValueError("invalid installation authorization")
                    updated = service.update_device_authorization(
                        device_id,
                        support_status,
                        admin_user_id=int(session["id"]),
                        reason=form.get("reason", "").strip() or None,
                        note=form.get("note", "").strip() or None,
                    )
                    if not updated:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "device_not_found"}, send_body=True, cache_control="no-store")
                        return
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_installation_authorization"}, send_body=True, cache_control="no-store")
                    return
                self._redirect(
                    self._safe_admin_return(form.get("return_to"), "/admin/devices"),
                    send_body=True,
                )
                return
            if request_path == "/admin/devices/public-compatibility":
                try:
                    device_id = form.get("device_id", "").strip()
                    action = form.get("publication_action", "").strip().upper()
                    if not device_id or action not in {"PUBLISH", "UNPUBLISH"}:
                        raise ValueError("invalid public compatibility review")
                    updated = service.update_public_compatibility_review(
                        device_id,
                        action=action,
                        admin_user_id=int(session["id"]),
                        note=form.get("note", "").strip() or None,
                    )
                    if not updated:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "device_not_found"}, send_body=True, cache_control="no-store")
                        return
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_public_compatibility_review"}, send_body=True, cache_control="no-store")
                    return
                self._redirect(
                    self._safe_admin_return(form.get("return_to"), "/admin/devices"),
                    send_body=True,
                )
                return
            if request_path in {f'/admin/update-diagnostics/{action}' for action in ('issue','plan','resolve','reopen')}:
                try:
                    diagnostic_id = str(UUID(form.get('diagnostic_id','')))
                    action = request_path.rsplit('/',1)[-1]
                    issue = _normalise_github_issue_reference(form.get('linked_github_issue',''))
                    changed = service.database.review_update_diagnostic(
                        diagnostic_id, action=action, admin_user_id=int(session['id']), linked_github_issue=issue,
                        planned_version=self._planned_version(form) if action == 'plan' else None,
                        resolution_reason=form.get('resolution_reason','').strip() or None,
                        resolution_note=form.get('planned_note' if action == 'plan' else 'resolution_note','').strip() or None)
                    if not changed:
                        self._send_json(HTTPStatus.NOT_FOUND, {'error':'update_diagnostic_not_found'},send_body=True,cache_control='no-store')
                        return
                except (ValueError,TypeError):
                    self._send_json(HTTPStatus.BAD_REQUEST, {'error':'invalid_update_diagnostic_review'},send_body=True,cache_control='no-store')
                    return
                self._redirect(self._safe_admin_return(form.get('return_to'), '/admin/update-diagnostics?diagnosticId='+diagnostic_id),send_body=True)
                return
            if request_path in {"/admin/diagnostics/resolve", "/admin/diagnostics/reopen"}:
                try:
                    operation_key = form.get("operation_key", "").strip()
                    is_resolve = request_path.endswith("/resolve")
                    linked_issue = _normalise_github_issue_reference(form.get("linked_github_issue", ""))
                    changed = service.update_diagnostic_lifecycle(
                        operation_key,
                        new_status="RESOLVED" if is_resolve else "ACTIVE",
                        admin_user_id=int(session["id"]),
                        resolution_reason=form.get("resolution_reason", "").strip() or None,
                        resolution_note=form.get("resolution_note", "").strip() or None,
                        linked_github_issue=linked_issue,
                    )
                    if not changed:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "diagnostic_not_found"}, send_body=True, cache_control="no-store")
                        return
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_diagnostic_lifecycle"}, send_body=True, cache_control="no-store")
                    return
                self._redirect(self._safe_admin_return(form.get("return_to"), "/admin"), send_body=True)
                return
            if request_path == "/admin/diagnostics/issue":
                try:
                    issue = _normalise_github_issue_reference(form.get("linked_github_issue", ""))
                    changed = service.update_diagnostic_issue(
                        form.get("operation_key", "").strip(),
                        linked_github_issue=issue,
                        admin_user_id=int(session["id"]),
                    )
                    if not changed:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "diagnostic_not_found"}, send_body=True, cache_control="no-store")
                        return
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_github_issue"}, send_body=True, cache_control="no-store")
                    return
                self._redirect(self._safe_admin_return(form.get("return_to"), "/admin"), send_body=True)
                return
            if request_path == "/admin/diagnostics/plan":
                try:
                    changed = service.plan_diagnostic(
                        form.get("operation_key", "").strip(),
                        planned_version=self._planned_version(form),
                        note=form.get("planned_note", ""),
                        admin_user_id=int(session["id"]),
                    )
                    if not changed:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "diagnostic_not_found"}, send_body=True, cache_control="no-store")
                        return
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_diagnostic_plan"}, send_body=True, cache_control="no-store")
                    return
                self._redirect(self._safe_admin_return(form.get("return_to"), "/admin"), send_body=True)
                return
            if request_path == "/admin/diagnostics/identity-source":
                try:
                    event_id = str(UUID(form.get("event_id", "")))
                    field = form.get("field", "")
                    raw_value = form.get("value", "").strip()
                    value = None if not raw_value else (int(raw_value) if field in {"caseSizeMm", "usbVendorID", "usbProductID"} else raw_value)
                    changed = service.database.correct_identity_source(event_id, field, value, form.get("reason", ""), int(session["id"]))
                    if not changed:
                        raise ValueError("event not found")
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_identity_source_correction"}, send_body=True, cache_control="no-store")
                    return
                self._redirect(self._safe_admin_return(form.get("return_to"), "/admin"), send_body=True)
                return
            if request_path == "/admin/devices/identity-mapping":
                try:
                    changed = service.database.review_identity_mapping(
                        int(form.get("mapping_id", "")), form.get("status", ""),
                        form.get("reason", ""), int(session["id"]))
                    if not changed:
                        raise ValueError("mapping not found")
                except IdentityResolutionError as exc:
                    self._send_json(HTTPStatus.CONFLICT, {"error": exc.code, "details": exc.details},
                                    send_body=True, cache_control="no-store")
                    return
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_mapping_review"}, send_body=True, cache_control="no-store")
                    return
                self._redirect(self._safe_admin_return(form.get("return_to"), "/admin/devices"), send_body=True)
                return
            if request_path == "/admin/diagnostics/identity":
                try:
                    identity_action = form.get("identity_action", "").strip().upper()
                    canonical_device_model_id = form.get("canonical_device_model_id", "").strip() or None
                    changed = service.resolve_compatibility_identity(
                        form.get("operation_key", "").strip(),
                        action=identity_action,
                        canonical_device_model_id=canonical_device_model_id,
                        admin_user_id=int(session["id"]),
                        reason=form.get("identity_reason", "").strip() or None,
                        note=form.get("identity_note", "").strip() or None,
                    )
                    if not changed:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "diagnostic_not_found"}, send_body=True, cache_control="no-store")
                        return
                except IdentityResolutionError as exc:
                    error_code = getattr(exc, "code", "invalid_identity_resolution")
                    status = HTTPStatus.CONFLICT if error_code in {
                        "identity_conflict_manual_required", "identity_code_conflict",
                        "identity_manual_reason_required",
                    } else (
                        HTTPStatus.NOT_FOUND if error_code in {"diagnostic_not_found", "canonical_device_not_found"} else HTTPStatus.BAD_REQUEST
                    )
                    payload = {"error": error_code}
                    details = getattr(exc, "details", None)
                    if isinstance(details, dict) and details:
                        payload["details"] = details
                    self._send_json(status, payload, send_body=True, cache_control="no-store")
                    return
                except ValueError:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_identity_resolution"}, send_body=True, cache_control="no-store")
                    return
                if identity_action in {"ASSIGN", "MANUAL_ASSIGN"} and canonical_device_model_id:
                    target = (
                        f"/admin/devices/{quote(canonical_device_model_id, safe='')}"
                        "?from=installations#installations"
                    )
                else:
                    target = self._safe_admin_return(form.get("return_to"), "/admin")
                self._redirect(target, send_body=True)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"}, send_body=True, cache_control="no-store")

        @staticmethod
        def _planned_version(form: dict[str, str]) -> str | None:
            """The submitted app version, or None only for the Remove plan button."""
            if form.get("plan_action") == "remove":
                return None
            version = form.get("planned_version", "").strip()
            if not version:
                raise ValueError("planned_version_required")
            return version

        @staticmethod
        def _safe_admin_return(value: str | None, default: str) -> str:
            target = (value or "").strip()
            if (
                target.startswith("/admin/diagnostics")
                or re.fullmatch(r"/admin/update-diagnostics(?:\?[^#\s]*)?", target)
                or re.fullmatch(r"/admin/device-identification(?:\?[^#\s]*)?", target)
                or target.startswith("/admin/review/github-issues")
                or target == PLANNED_FIXES_PATH
                or re.fullmatch(r"/admin/review/identity(?:#[-A-Za-z0-9._~]+)?", target)
                or re.fullmatch(
                    r"/admin/devices/[A-Za-z0-9._~-]+(?:\?[^#\s]*)?(?:#[-A-Za-z0-9._~]+)?",
                    target,
                )
            ) and "//" not in target:
                return target
            return default

        def _admin_setup(self, form: dict[str, str]) -> None:
            client = f"admin-setup:{self._client_ip()}"
            if self._rate_limited((client, 10, 900)):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}, send_body=True, cache_control="no-store")
                return
            if form.get("password") != form.get("password_confirmation"):
                self._send_admin_html(setup_page(error="Passwords do not match."), send_body=True, status=HTTPStatus.BAD_REQUEST)
                return
            if self._rate_limited((client, 10, 900), record=True):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}, send_body=True, cache_control="no-store")
                return
            try:
                service.setup_admin(form.get("username", ""), form.get("password", ""), form.get("bootstrap_secret", ""))
            except AdminValidationError as exc:
                self._send_admin_html(setup_page(error=str(exc)), send_body=True, status=HTTPStatus.BAD_REQUEST)
                return
            request_times[client].clear()
            self._redirect("/admin/login", send_body=True)

        def _admin_login(self, form: dict[str, str]) -> None:
            client = f"admin-login:{self._client_ip()}"
            # Counted before the slow password check so parallel attempts cannot all pass the limit.
            if self._rate_limited((client, 10, 900), record=True):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}, send_body=True, cache_control="no-store")
                return
            try:
                session_token, csrf_token = service.login_admin(form.get("username", ""), form.get("password", ""))
            except AdminValidationError as exc:
                self._send_admin_html(login_page(error=str(exc)), send_body=True, status=HTTPStatus.UNAUTHORIZED)
                return
            request_times[client].clear()
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", "/admin")
            self._set_admin_cookies(session_token, csrf_token)
            self._admin_headers(content_length=0)
            self.end_headers()

        def _handle_public_statistics(self, *, send_body: bool) -> None:
            try:
                query = parse_qs(urlsplit(self.path).query)
                limit = max(1, min(PUBLIC_ROWS_MAX_LIMIT, int(query.get("limit", ["5"])[0])))
                rows = service.public_statistics(limit)
            except (ValueError, LookupError):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"}, send_body=send_body, cache_control="no-store")
                return
            except Exception:
                LOGGER.exception("public compatibility statistics failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "statistics_unavailable"}, send_body=send_body, cache_control="no-store")
                return
            models = [{
                "model": row["model"],
                "canonicalModel": row.get("canonical_model"),
                "compatibilityIdentity": row.get("compatibility_identity"),
                "variant": row.get("variant"),
                "caseSizeMm": row.get("case_size_mm"),
                "displayType": row.get("display_type"),
                "canonicalDeviceId": row.get("canonical_device_model_id"),
                **_public_install_counts(row),
                "reconnectVerifiedInstallations": int(row.get("reconnect_verified_install_count") or 0),
                "evidenceStatus": row["calculated_status"],
                "lastEvidence": row["last_evidence"].isoformat() if isinstance(row.get("last_evidence"), datetime) else row.get("last_evidence"),
                "mapCapable": row.get("recognized_map_capable_evidence") is True,
            } for row in rows]
            self._send_json(HTTPStatus.OK, {"schemaVersion": 2, "generatedAt": datetime.now(timezone.utc).isoformat(), "models": models}, send_body=send_body, cache_control="public, max-age=300, stale-while-revalidate=3600")

        def _handle_public_models(self, *, send_body: bool) -> None:
            try:
                query = parse_qs(urlsplit(self.path).query)
                limit = max(1, min(PUBLIC_ROWS_MAX_LIMIT, int(query.get("limit", ["500"])[0])))
                rows = service.public_models(limit)
            except (ValueError, LookupError):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"}, send_body=send_body, cache_control="no-store")
                return
            except Exception:
                LOGGER.exception("public compatibility model projection failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "statistics_unavailable"}, send_body=send_body, cache_control="no-store")
                return

            models = []
            for row in rows:
                image = None
                asset_url = row.get("asset_url")
                if (
                    row.get("asset_status") == "AVAILABLE"
                    and isinstance(asset_url, str)
                    and asset_url.startswith(CONTROLLED_ASSET_PREFIX)
                    and isinstance(row.get("asset_storage_key"), str)
                    and public_asset_source(row) is not None
                    and not (row.get("asset_scope") == "GENERIC"
                             and _official_source_image_url(row.get("source_image_url")))
                ):
                    image = {
                        "url": asset_url,
                        "origin": "controlled",
                        "status": "AVAILABLE",
                        "scope": row.get("asset_scope") or "MODEL",
                    }
                if image is None:
                    source_image_url = _official_source_image_url(row.get("source_image_url"))
                    if source_image_url:
                        image = {"url": source_image_url, "origin": "garmin-source", "status": "SOURCE"}
                if image is None:
                    image = generic_fallback_image()
                # The catalog row names a resolved model. A review display name
                # is keyed by the reported identity, which two generations can
                # share ("EPIX"), so it may name the other generation.
                catalog_model = str(row.get("catalog_model") or "").strip()
                catalog_variant = str(row.get("catalog_variant") or "").strip()
                catalog_label = f"{catalog_model} · {catalog_variant}" if catalog_model and catalog_variant else catalog_model
                models.append({
                    "model": catalog_label or row.get("model") or row.get("evidence_model"),
                    "canonicalModel": row.get("canonical_model") or row.get("evidence_model"),
                    "family": row.get("family") or "other",
                    "familyName": row.get("family_name") or row.get("family") or "Other",
                    "compatibilityIdentity": row.get("compatibility_identity"),
                    "variant": row.get("variant"),
                    "caseSizeMm": row.get("case_size_mm"),
                    "displayType": row.get("display_type"),
                    "screenTechnology": row.get("screen_technology"),
                    "solar": row.get("solar"), "inReach": row.get("inreach"),
                    "canonicalDeviceId": row.get("canonical_device_model_id"),
                    **_public_install_counts(row),
                    "reconnectVerifiedInstallations": int(row.get("reconnect_verified_install_count") or 0),
                    "evidenceStatus": row.get("calculated_status"),
                    "lastEvidence": row["last_evidence"].isoformat() if isinstance(row.get("last_evidence"), datetime) else row.get("last_evidence"),
                    "image": image,
                })
            self._send_json(
                HTTPStatus.OK,
                {"schemaVersion": 1, "generatedAt": datetime.now(timezone.utc).isoformat(), "models": models},
                send_body=send_body,
                cache_control="public, max-age=300, stale-while-revalidate=3600",
            )

        def _read_form(self) -> dict[str, str] | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > 16_384:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "invalid_size"}, send_body=True, cache_control="no-store")
                return None
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/x-www-form-urlencoded":
                self._send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "invalid_content_type"}, send_body=True, cache_control="no-store")
                return None
            try:
                values = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True, max_num_fields=12)
                if any("\x00" in key or "\x00" in item for key, items in values.items() for item in items):
                    raise ValueError("NUL is not valid admin text")
            except (UnicodeDecodeError, ValueError):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_form"}, send_body=True, cache_control="no-store")
                return None
            return {key: items[-1] for key, items in values.items()}

        def _read_json(self, *, allow_empty: bool = False) -> dict[str, Any] | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length == 0 and allow_empty:
                return {}
            if length <= 0 or length > 16_384:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": "invalid_size"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return None
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self._send_json(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    {"error": "invalid_content_type"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return None
            try:
                document = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "invalid_json"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return None
            if not isinstance(document, dict):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"error": "invalid_json_object"},
                    send_body=True,
                    cache_control="no-store",
                    noindex=True,
                )
                return None
            return document

        def _request_id(self) -> str:
            candidate = self.headers.get("X-Request-Id", "").strip()
            if re.fullmatch(r"[A-Za-z0-9._:-]{1,120}", candidate):
                return candidate
            return str(uuid4())

        def _session_cookie(self) -> str | None:
            return self._cookie_value("terento_admin_session")

        def _csrf_cookie(self) -> str | None:
            return self._cookie_value("terento_admin_csrf")

        def _cookie_value(self, name: str) -> str | None:
            if self._agent_capture is not None:
                return None  # An agent read never uses a browser's cookies.
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie", ""))
            except Exception:
                return None
            morsel = cookie.get(name)
            return morsel.value if morsel else None

        def _admin_period(self, query: dict[str, list[str]], default: str, *, shared: bool = True) -> str:
            """The Admin period: the link's, else the one last chosen on any
            period page (one filter for all of Admin), else the page default.
            ``shared=False`` ignores the remembered choice (exports use only
            the link's period)."""
            candidates = [query.get("period", [""])[-1]]
            if shared:
                candidates.append(self._cookie_value("terento_admin_period") or "")
            for candidate in candidates:
                if candidate in ADMIN_PERIODS:
                    return candidate
            return default

        def _set_admin_cookies(self, session_token: str, csrf_token: str) -> None:
            attributes = f"Max-Age={service.admin_session_ttl_seconds}; Path=/admin; Secure; HttpOnly; SameSite=Strict"
            self.send_header("Set-Cookie", f"terento_admin_session={session_token}; {attributes}")
            self.send_header("Set-Cookie", f"terento_admin_csrf={csrf_token}; {attributes}")

        def _send_admin_error(
            self, status: HTTPStatus, message: str, session: dict[str, Any] | None = None,
            csrf_token: str | None = None, *, send_body: bool,
        ) -> None:
            """HTML routes answer with an HTML page inside the admin chrome (ADM-26)."""
            self._send_admin_html(
                admin_error_page(int(status), message, session, csrf_token or ""),
                send_body=send_body, status=status,
            )

        def _send_admin_html(
            self, body: bytes, *, send_body: bool, status: HTTPStatus = HTTPStatus.OK
        ) -> None:
            if self._agent_capture is not None:
                self._agent_capture.update(kind="html", status=status, body=body)
                return
            nonce = secrets.token_urlsafe(18)
            body = body.replace(
                _ADMIN_NONCE_PLACEHOLDER.encode("ascii"), nonce.encode("ascii")
            )
            self.send_response(status)
            self._admin_headers(content_length=len(body), nonce=nonce)
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def _admin_headers(self, *, content_length: int, nonce: str | None = None) -> None:
            self._common_headers(
                cache_control="no-store",
                content_type="text/html; charset=utf-8",
                content_length=content_length,
            )
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            script_policy = f"script-src 'nonce-{nonce}'" if nonce else "script-src 'none'"
            self.send_header(
                "Content-Security-Policy",
                f"default-src 'none'; {script_policy}; connect-src 'self'; style-src 'self' 'unsafe-inline' https://terento.app; font-src https://terento.app; img-src https://terento.app https://api.terento.app https://res.garmin.com data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
            )
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

        def _redirect(
            self, location: str, *, send_body: bool, clear_cookie: bool = False
        ) -> None:
            safe_location = location.replace("\r", "").replace("\n", "")
            if not safe_location.startswith("/") or safe_location.startswith("//"):
                safe_location = "/admin"
            if self._agent_capture is not None:
                self._agent_capture.update(kind="redirect", status=HTTPStatus.SEE_OTHER, location=safe_location)
                return
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", safe_location)
            if clear_cookie:
                expired = "Max-Age=0; Path=/admin; Secure; HttpOnly; SameSite=Strict"
                self.send_header("Set-Cookie", f"terento_admin_session=; {expired}")
                self.send_header("Set-Cookie", f"terento_admin_csrf=; {expired}")
            self._admin_headers(content_length=0)
            self.end_headers()

        def _rate_limited(self, *limits: tuple[str, int, int], record: bool = False) -> bool:
            """True when any (key, limit, window) is full; otherwise optionally count this hit in all."""
            with rate_lock:
                now = time.monotonic()
                sweep_counter[0] += 1
                if sweep_counter[0] % RATE_LIMIT_SWEEP_INTERVAL == 0:
                    for stale_key, stale in list(request_times.items()):
                        if not stale or stale[-1] < now - request_windows.get(stale_key, 0):
                            request_times.pop(stale_key, None)
                            request_windows.pop(stale_key, None)
                for key, limit, window in limits:
                    request_windows[key] = window
                    recent = request_times[key]
                    while recent and recent[0] < now - window:
                        recent.popleft()
                    if len(recent) >= limit:
                        return True
                if record:
                    for key, _, _ in limits:
                        request_times[key].append(now)
                return False

        def _intake_body(self, *limits: tuple[str, int, int], max_bytes: int, noindex: bool = False,
                         authorized: Any = None) -> bytes | None:
            """Shared anonymous-intake gate; sends the error reply and returns None on rejection.

            Only well-formed requests count toward the limits, and the final
            check-and-count is atomic so concurrent requests cannot overshoot.
            """
            reply = lambda status, error: self._send_json(
                status, {"error": error}, send_body=True, cache_control="no-store", noindex=noindex,
            )
            if self._rate_limited(*limits):
                reply(HTTPStatus.TOO_MANY_REQUESTS, "rate_limited")
                return None
            if authorized is not None and not authorized():
                reply(HTTPStatus.UNAUTHORIZED, "unauthorized")
                return None
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0 or length > max_bytes:
                reply(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "invalid_size")
                return None
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                reply(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "invalid_content_type")
                return None
            if self._rate_limited(*limits, record=True):
                reply(HTTPStatus.TOO_MANY_REQUESTS, "rate_limited")
                return None
            return self.rfile.read(length)

        def _handle_asset(self, request_path: str, *, send_body: bool) -> None:
            try:
                asset = service.asset_response(request_path)
            except Exception:  # pragma: no cover - filesystem/deployment failure
                LOGGER.exception("asset response generation failed")
                asset = None
            if asset is None:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "asset_not_found"},
                    send_body=send_body,
                    cache_control="no-store",
                )
                return

            body, sha256, content_type = asset
            etag = f'"{sha256}"'
            if _not_modified(self.headers.get("If-None-Match"), etag):
                self.send_response(HTTPStatus.NOT_MODIFIED)
                self._common_headers(
                    cache_control="public, max-age=31536000, immutable",
                    content_type=content_type,
                    etag=etag,
                )
                self.end_headers()
                return
            self.send_response(HTTPStatus.OK)
            self._common_headers(
                cache_control="public, max-age=31536000, immutable",
                content_type=content_type,
                content_length=len(body),
                etag=etag,
            )
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def _handle_preview_tile(self, request_path: str, *, send_body: bool) -> None:
            try:
                tile = service.preview_tile_response(request_path)
            except Exception:  # pragma: no cover - filesystem/deployment failure
                LOGGER.exception("preview tile response failed")
                tile = None
            if tile is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "tile_not_found"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            body, etag = tile
            immutable = "public, max-age=31536000, immutable"
            if _not_modified(self.headers.get("If-None-Match"), etag):
                self.send_response(HTTPStatus.NOT_MODIFIED)
                self._common_headers(cache_control=immutable, content_type="image/webp", etag=etag)
                self.send_header("X-Robots-Tag", "noindex")
                self.end_headers()
                return
            self.send_response(HTTPStatus.OK)
            self._common_headers(cache_control=immutable, content_type="image/webp", content_length=len(body), etag=etag)
            self.send_header("X-Robots-Tag", "noindex")
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def _handle_preview_manifest(self, *, send_body: bool) -> None:
            try:
                body = service.preview_manifest_response()
            except Exception:
                LOGGER.exception("preview manifest generation failed")
                self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "previews_unavailable"}, send_body=send_body, cache_control="no-store", noindex=True)
                return
            self.send_response(HTTPStatus.OK)
            self._common_headers(cache_control="public, max-age=300", content_length=len(body))
            self.send_header("X-Robots-Tag", "noindex")
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def _handle_health(self, *, send_body: bool) -> None:
            try:
                if not service.health():
                    raise RuntimeError("service is not ready")
            except Exception:  # pragma: no cover - database availability is deployment state
                LOGGER.exception("catalog health check failed")
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {"status": "error"},
                    send_body=send_body,
                    cache_control="no-store",
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"status": "ok"},
                send_body=send_body,
                cache_control="no-store",
            )

        def _handle_catalog(
            self,
            response_factory: Any,
            *,
            send_body: bool,
            unavailable_error: str,
            cache_control: str = "public, max-age=300, stale-while-revalidate=86400",
        ) -> None:
            try:
                body, etag, updated_at = response_factory()
            except Exception:  # pragma: no cover - database availability is deployment state
                LOGGER.exception("catalog response generation failed")
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {"error": unavailable_error},
                    send_body=send_body,
                    cache_control="no-store",
                )
                return

            last_modified = _http_date(updated_at)
            etag_header = self.headers.get("If-None-Match")
            not_modified = cache_control != "no-store" and (
                _not_modified(etag_header, etag)
                if etag_header
                else _not_modified_since(
                    self.headers.get("If-Modified-Since"), updated_at
                )
            )
            if not_modified:
                self.send_response(HTTPStatus.NOT_MODIFIED)
                self._common_headers(
                    cache_control=cache_control,
                    etag=etag,
                    last_modified=last_modified,
                )
                self.end_headers()
                return

            self.send_response(HTTPStatus.OK)
            self._common_headers(
                cache_control=cache_control,
                etag=etag,
                last_modified=last_modified,
                content_type="application/json; charset=utf-8",
                content_length=len(body),
            )
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def _send_json(
            self,
            status: HTTPStatus,
            document: Any,
            *,
            send_body: bool,
            cache_control: str,
            noindex: bool = False,
        ) -> None:
            if self._agent_capture is not None:
                # Round-trip so dates and decimals look as the owner's JSON does.
                self._agent_capture.update(kind="json", status=status, document=json.loads(
                    json.dumps(document, default=_format_json_value)))
                return
            body = json.dumps(document, default=_format_json_value, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self._common_headers(
                cache_control=cache_control,
                content_type="application/json; charset=utf-8",
                content_length=len(body),
            )
            if noindex:
                self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.end_headers()
            if send_body:
                self.wfile.write(body)

        def _common_headers(
            self,
            *,
            cache_control: str,
            content_type: str = "application/json; charset=utf-8",
            content_length: int | None = None,
            etag: str | None = None,
            last_modified: str | None = None,
        ) -> None:
            self.send_header("Content-Type", content_type)
            if content_length is not None:
                self.send_header("Content-Length", str(content_length))
            self.send_header("Cache-Control", cache_control)
            if etag is not None:
                self.send_header("ETag", etag)
            if last_modified is not None:
                self.send_header("Last-Modified", last_modified)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.send_header("X-Frame-Options", "DENY")
            # Admin HTML sends its own nonce CSP; a second CSP header would intersect and block it.
            if not content_type.startswith("text/html"):
                self.send_header(
                    "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
                )

        def log_message(self, format: str, *args: Any) -> None:
            LOGGER.info("%s - %s", self.address_string(), format % args)

    return Handler


def _evidence_delivery_ids(raw: bytes) -> tuple[str, str]:
    """Only syntactically valid random report/session UUIDs may enter logs."""
    try:
        value = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return "unavailable", "unavailable"
    if not isinstance(value, dict):
        return "unavailable", "unavailable"
    def safe_id(key: str) -> str:
        candidate = value.get(key)
        if not isinstance(candidate, str) or not re.fullmatch(
            r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", candidate
        ):
            return "unavailable"
        return str(UUID(candidate))
    return safe_id("id"), safe_id("operationId")


def _provider_activation_gate(
    provider_id: str,
    detail: dict[str, Any],
    runs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return the evidence required before a known provider may be activated."""

    health = detail.get("health") if isinstance(detail.get("health"), dict) else {}
    latest_run = runs[0] if runs else {}
    packages = [
        package
        for package in detail.get("packages", [])
        if str(package.get("availability") or "").upper() != "RETIRED"
    ]
    expected_package_count = 177 if provider_id == "opentopomap" else None
    latest_package_count = _non_negative_int(latest_run.get("package_count"))
    latest_artifact_count = _non_negative_int(latest_run.get("artifact_count"))
    catalog_package_count = len(packages)
    available_package_count = sum(
        1 for package in packages
        if str(package.get("availability") or "").upper() == "AVAILABLE"
    )
    broken_artifact_count = sum(
        _non_negative_int(package.get("broken_artifact_count"))
        for package in packages
    )
    unvalidated_artifact_count = sum(
        _non_negative_int(package.get("unvalidated_artifact_count"))
        for package in packages
    )
    missing_main_artifact_count = sum(
        1
        for package in packages
        if _non_negative_int(package.get("main_artifact_count")) < 1
    )

    blockers: list[dict[str, str]] = []

    def block(code: str, message: str) -> None:
        blockers.append({"code": code, "message": message})

    health_status = str(health.get("status") or "UNKNOWN").upper()
    if health_status != "HEALTHY":
        block("health_not_healthy", f"Latest provider health is {health_status}, not HEALTHY.")
    if detail.get("last_catalog_sync") is None:
        block("catalog_not_synced", "No successful catalog sync is recorded.")

    collection_status = str(latest_run.get("status") or "NONE").upper()
    if collection_status != "SUCCEEDED":
        block("catalog_collection_not_succeeded", "No successful catalog collection is recorded.")
    if latest_package_count < 1 or latest_artifact_count < 1:
        block("catalog_collection_empty", "The latest successful collection has no packages and artifacts.")
    if expected_package_count is not None:
        if latest_package_count != expected_package_count:
            block(
                "catalog_package_count_mismatch",
                f"The latest collection has {latest_package_count} packages; {expected_package_count} are required.",
            )
        if latest_artifact_count != expected_package_count:
            block(
                "catalog_artifact_count_mismatch",
                f"The latest collection has {latest_artifact_count} artifacts; {expected_package_count} are required.",
            )
    if catalog_package_count != latest_package_count:
        block(
            "catalog_snapshot_incomplete",
            f"The stored catalog has {catalog_package_count} current packages; the latest collection has {latest_package_count}.",
        )
    if available_package_count != catalog_package_count:
        block("packages_not_available", "Every current package must be AVAILABLE.")
    if broken_artifact_count:
        block("broken_artifacts", f"{broken_artifact_count} broken artifact(s) remain.")
    if unvalidated_artifact_count:
        block("unvalidated_artifacts", f"{unvalidated_artifact_count} artifact(s) are not VALIDATED.")
    if missing_main_artifact_count:
        block("missing_main_artifacts", f"{missing_main_artifact_count} package(s) have no validated main artifact.")

    return {
        "canActivate": not blockers,
        "blockers": blockers,
        "expectedPackageCount": expected_package_count,
        "latestHealthStatus": health_status,
        "latestCollectionStatus": collection_status,
        "latestCollectionPackageCount": latest_package_count,
        "latestCollectionArtifactCount": latest_artifact_count,
        "catalogPackageCount": catalog_package_count,
        "availablePackageCount": available_package_count,
        "brokenArtifactCount": broken_artifact_count,
        "unvalidatedArtifactCount": unvalidated_artifact_count,
        "missingMainArtifactCount": missing_main_artifact_count,
        "lastCatalogSync": _format_json_value(detail.get("last_catalog_sync")),
    }


def _non_negative_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _optional_nonnegative_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _provider_summary_payload(
    definition: Any,
    row: dict[str, Any],
) -> dict[str, Any]:
    provider_id = str(row.get("provider_id") or getattr(definition, "id", ""))
    package_count = row.get("active_package_count")
    if package_count is None and row.get("packages") is not None:
        package_count = sum(
            1
            for package in row.get("packages", [])
            if package.get("availability") == "AVAILABLE"
        )
    affected_package_count = row.get("affected_package_count")
    if affected_package_count is None and "broken_package_count" in row:
        affected_package_count = row.get("broken_package_count")
    problematic_source_count = row.get("problematic_source_count")
    if problematic_source_count is None and "broken_url_count" in row:
        problematic_source_count = row.get("broken_url_count")
    package_count = _optional_nonnegative_int(package_count)
    affected_package_count = _optional_nonnegative_int(affected_package_count)
    problematic_source_count = _optional_nonnegative_int(problematic_source_count)
    return {
        "id": provider_id,
        "name": row.get("provider_name") or getattr(definition, "name", provider_id),
        "adapterId": row.get("adapter_id") or getattr(definition, "adapter_id", provider_id),
        "status": row.get("status") or getattr(definition, "default_status", "ACTIVE"),
        "health": row.get("health") or "UNKNOWN",
        "website": row.get("website") or getattr(definition, "website", None),
        "license": row.get("license_information") or getattr(definition, "license", None),
        "attribution": row.get("attribution") or getattr(definition, "attribution", None),
        "licenseUrl": row.get("license_url") or getattr(definition, "license_url", None),
        "lastCatalogSync": _format_json_value(row.get("last_catalog_sync")),
        "lastHealthCheck": _format_json_value(row.get("last_checked_at")),
        "lastDownloadTest": _format_json_value(row.get("last_checked_at")),
        "lastHealthError": row.get("last_error"),
        "lastCollectionAttempt": _format_json_value(row.get("last_collection_attempt_at")),
        "lastCollectionFinished": _format_json_value(row.get("last_collection_finished_at")),
        "lastCollectionStatus": row.get("last_collection_status") or "UNKNOWN",
        "lastCollectionErrorCode": row.get("last_collection_error_code"),
        "lastCollectionErrorDetail": row.get("last_collection_error_detail"),
        "lastCollectionSuccess": _format_json_value(row.get("last_collection_success_at")),
        "latestRelease": row.get("latest_release"),
        "packageReleases": row.get("package_releases") or [],
        "latestReleaseDetectedAt": _format_json_value(row.get("latest_release_detected_at")),
        "packageCount": package_count,
        "affectedPackageCount": affected_package_count,
        "problematicSourceCount": problematic_source_count,
        # Compatibility aliases. New admin surfaces use the explicit units above.
        "brokenPackageCount": affected_package_count,
        "brokenUrlCount": problematic_source_count,
    }


def _provider_detail_payload(
    definition: Any,
    detail: dict[str, Any],
) -> dict[str, Any]:
    payload = _provider_summary_payload(definition, detail)
    payload["sources"] = _format_json_value(detail.get("sources") or [])
    payload["maps"] = _format_json_value(detail.get("packages") or [])
    packages = detail.get("packages") or []
    current_packages = [
        package for package in packages
        if str(package.get("availability") or "").upper() != "RETIRED"
    ]
    broken_counts = [
        _optional_nonnegative_int(package.get("broken_artifact_count"))
        for package in current_packages
    ]
    broken_packages = [
        package for package, count in zip(current_packages, broken_counts)
        if count is not None and count > 0
    ]
    problematic_sources = {
        str(artifact.get("source_url"))
        for package in current_packages
        for artifact in package.get("artifacts") or []
        if str(artifact.get("validation_status") or "").upper() in {"FAILED", "UNAVAILABLE"}
        and artifact.get("source_url")
    }
    payload["affectedPackageCount"] = (
        len(broken_packages)
        if all(count is not None for count in broken_counts)
        else None
    )
    payload["problematicSourceCount"] = len(problematic_sources)
    latest_health = detail.get("health") or {}
    payload["health"] = _format_json_value(latest_health)
    payload["healthStatus"] = latest_health.get("status") if isinstance(latest_health, dict) else "UNKNOWN"
    payload["lastHealthCheck"] = _format_json_value(latest_health.get("checked_at")) if isinstance(latest_health, dict) else None
    payload["lastDownloadTest"] = payload["lastHealthCheck"]
    from .provider_monitoring import monitoring_state, provider_block_reason
    interval = detail.get("health_check_interval_hours", 1)
    payload["monitoring"] = monitoring_state(latest_health.get("checked_at"), interval, retry_at=detail.get("health_retry_not_before"))
    if payload["status"] != "ACTIVE":
        payload["monitoring"]["nextCheckAt"] = None
    payload["downloadBlockReason"] = provider_block_reason(payload["status"],
        latest_health.get("download_status"), latest_health.get("checked_at"), interval, retry_at=detail.get("health_retry_not_before"))
    payload["healthHistory"] = _format_json_value(detail.get("health_history") or [])
    return {"schemaVersion": 1, "provider": payload}


def _format_json_value(value: Any) -> Any:
    if isinstance(value, datetime):
        normalized = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return normalized.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    if hasattr(value, "isoformat") and not isinstance(value, (str, bytes)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _format_json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_format_json_value(item) for item in value]
    return value


def serve(service: CatalogService, host: str, port: int) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(service))
    LOGGER.info("catalog API listening on %s:%d", host, port)
    try:
        server.serve_forever()
    finally:
        server.server_close()


def _http_date(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return format_datetime(value.astimezone(timezone.utc), usegmt=True)


def _not_modified(header: str | None, etag: str) -> bool:
    if not header:
        return False
    return any(item.strip() in (etag, "*") for item in header.split(","))


def _not_modified_since(header: str | None, updated_at: datetime) -> bool:
    if not header:
        return False
    try:
        requested = parsedate_to_datetime(header)
    except (TypeError, ValueError, IndexError, OverflowError):
        return False
    if requested.tzinfo is None:
        requested = requested.replace(tzinfo=timezone.utc)
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    return updated_at.astimezone(timezone.utc).replace(microsecond=0) <= requested
