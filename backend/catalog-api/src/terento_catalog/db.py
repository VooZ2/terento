from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .identity_assessment import (
    assess_identity,
    apply_corrections,
    hard_identity_conflicts,
    indistinguishable_candidates,
    selected_identity_conflicts,
    validate_correction,
)
from .failure_context import validate_event_contexts
from .installation_problems import RESOLUTION_REASONS, WATCH_SIDE_FAILURE_SQL, plan_target
from .compatibility_status import calculate_compatibility_status
from .models import RETAIL_RETIREMENT_MISSED_RUNS, CollectedDevice, CollectedMap
from .asset_attribution import normalize_asset_source
from .historical_devices import historical_device_for_event
from .provider_catalog import ProviderDefinition, ProviderSnapshot
from .provider_health import ProviderHealthResult
from .github_issue_sync import sync_health
from .telemetry import is_local_release_label
from .web_installer import identity_event as web_installer_identity_event
from .statistics_exclusions import classify_compatibility_event
from .statistics_periods import ADMIN_PERIODS, PERIOD_BUCKETS, all_time_bucket, period_start


# One predicate for the "install failed · no device diagnostic" review task,
# shared by the Needs attention count and the Dashboard item list. Expects the
# aliases e (map_download_event), mp (its package) and review_task.
MISSING_DIAGNOSTIC_GAP_WHERE = """
    e.is_local_test IS NOT TRUE
    AND e.statistics_exclusion_code IS NULL
    AND e.event_type = 'INSTALL_FAILED'
    AND e.outcome = 'FAILED'
    AND COALESCE(review_task.status, 'OPEN') = 'OPEN'
    -- An OUT_OF_SCOPE_PREWRITE diagnostic for this result is a policy block:
    -- it contributes no review task (STATISTICS_CONTRACT), so it suppresses
    -- the gap instead of counting as a missing diagnostic.
    AND NOT EXISTS (
        SELECT 1 FROM compatibility_evidence_event AS excluded
        WHERE excluded.is_local_test IS NOT TRUE
          AND excluded.statistics_exclusion_code = 'OUT_OF_SCOPE_PREWRITE'
          AND excluded.operation_id = e.operation_id
          AND (e.map_result_index IS NULL OR excluded.map_result_index = e.map_result_index)
    )
    AND (
        NOT EXISTS (
            -- Any retained nonlocal diagnostic for the result is present
            -- evidence, including a statistics-excluded one.
            SELECT 1 FROM compatibility_evidence_event AS diagnostic
            WHERE diagnostic.is_local_test IS NOT TRUE
              AND diagnostic.operation_id = e.operation_id
              AND diagnostic.map_result_index IS NOT NULL
              AND (e.map_result_index IS NULL OR diagnostic.map_result_index=e.map_result_index)
              AND diagnostic.provider = e.provider_id
              AND (
                  diagnostic.region IS NOT DISTINCT FROM e.region
                  OR (
                      mp.provider_id = e.provider_id
                      AND diagnostic.region IN (
                          mp.provider_region_id, mp.canonical_region_id, mp.region
                      )
                      AND e.region IN (
                          mp.provider_region_id, mp.canonical_region_id, mp.region
                      )
                  )
              )
        )
        OR EXISTS (
            -- A sibling package in the same region makes a region-only
            -- diagnostic match ambiguous. Surface the gap instead of
            -- claiming either sibling.
            SELECT 1
            FROM map_download_event AS sibling
            LEFT JOIN map_package AS sibling_package
              ON sibling_package.id = COALESCE(sibling.map_package_id, sibling.reported_map_id)
            WHERE sibling.is_local_test IS NOT TRUE
              AND sibling.statistics_exclusion_code IS NULL
              AND sibling.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')
              -- Install terminals never carry an acquisition ID (intake rejects
              -- it); stating it lets PostgreSQL use the operation index.
              AND sibling.acquisition_id IS NULL
              AND sibling.operation_id = e.operation_id
              AND sibling.provider_id = e.provider_id
              AND COALESCE(sibling.map_package_id, sibling.reported_map_id)
                  IS DISTINCT FROM COALESCE(e.map_package_id, e.reported_map_id)
              AND COALESCE(
                  sibling_package.canonical_region_id,
                  sibling_package.provider_region_id,
                  sibling_package.region,
                  sibling.region
              ) IS NOT DISTINCT FROM COALESCE(
                  mp.canonical_region_id,
                  mp.provider_region_id,
                  mp.region,
                  e.region
              )
        )
    )
"""

# The single canonical "open installation problem" population (STATISTICS_CONTRACT,
# Needs attention). Unit: one operation (batch). An operation is an open problem
# when it has an ACTIVE, nonlocal, non-excluded diagnostic with phase FAILED that
# is neither a provider download/pre-install failure nor a watch-side failure
# (installation_problems.WATCH_SIDE_FAILURE_SQL), and no linked GitHub issue
# (a linked issue moves the same task to the GitHub category). Each operation is
# attributed to exactly one identity so per-identity counts sum to the total.
INSTALLATION_PROBLEM_OPERATIONS_CTE = """
    installation_review_rows AS (
        SELECT
            COALESCE(operation_id::text, 'legacy:' || event_id::text) AS operation_key,
            CASE WHEN NULLIF(btrim(canonical_device_model_id), '') IS NOT NULL
                 THEN 'canonical:' || btrim(canonical_device_model_id)
                 ELSE 'identity:' || COALESCE(NULLIF(btrim(compatibility_identity), ''),
                                              NULLIF(btrim(model), ''), 'Unknown')
            END AS identity_key,
            (
                phase_outcome = 'FAILED'
                AND NOT (
                    write_started IS FALSE
                    AND (
                        failure_stage = 'download'
                        OR failure_code = 'INSTALL_BLOCKED_DOWNLOAD_FAILED'
                    )
                )
                AND NOT COALESCE(""" + WATCH_SIDE_FAILURE_SQL + """, FALSE)
                AND diagnostic_workflow_status <> 'PLANNED'
            ) AS is_failure,
            diagnostic_workflow_status = 'PLANNED' AS is_planned,
            NULLIF(btrim(linked_github_issue), '') IS NOT NULL AS has_github_issue,
            (
                canonical_device_model_id IS NULL
                AND COALESCE(identity_resolution_state, 'UNRESOLVED')
                    NOT IN ('RESOLVED', 'NOT_IDENTIFIABLE')
                AND NOT (
                    write_started IS FALSE
                    AND (
                        failure_stage = 'download'
                        OR failure_code = 'INSTALL_BLOCKED_DOWNLOAD_FAILED'
                    )
                )
            ) AS identity_pending,
            terento_is_app_store_release(release_label) AS app_store
        FROM compatibility_evidence_event
        WHERE diagnostic_status = 'ACTIVE'
          AND is_local_test IS NOT TRUE
          AND statistics_exclusion_code IS NULL
    ), operation_reviews AS (
        SELECT
            operation_key,
            bool_or(has_github_issue) AS has_github_issue,
            -- One state per operation: open while any failed result waits for a
            -- decision, else planned, else followed in its GitHub issue.
            bool_or(is_failure) AND NOT bool_or(has_github_issue) AS is_open_problem,
            bool_or(is_planned) AND NOT (bool_or(is_failure) AND NOT bool_or(has_github_issue)) AS is_planned,
            bool_or(identity_pending) AS identity_pending,
            min(identity_key) FILTER (WHERE is_failure) AS problem_identity_key,
            bool_or(app_store) AS app_store
        FROM installation_review_rows
        GROUP BY operation_key
    )
"""


class IdentityResolutionError(ValueError):
    """Safe, user-facing validation failure for an identity review action."""

    def __init__(self, code: str, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


def _overview_time_zone(value: str) -> ZoneInfo:
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


_BUNDLE_IMAGE = re.compile(r"/products/(?:BUNDLE|BNDL)", re.IGNORECASE)


def collected_image_url(collected: str | None, stored: str | None) -> str | None:
    """The photo a catalog collection stores for a model.

    Garmin's category page sometimes shows a model by a sales bundle (watch
    with extra bands). Such a photo never replaces a photo of the device alone.
    """
    if collected and stored and _BUNDLE_IMAGE.search(collected) and not _BUNDLE_IMAGE.search(stored):
        return stored
    return collected


def usb_code_models(mappings: list[dict[str, Any]], learned: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Every catalog model each USB model code may name: each catalog mapping
    that is not rejected, and each model a confirmed watch reported the code with."""
    models: dict[str, set[str]] = {}
    for item in [*(m for m in mappings if m["kind"] == "USB" and m["status"] != "REJECTED"), *learned]:
        models.setdefault(item["value"], set()).add(item["device_model_id"])
    return models


def web_installer_identity(
    row: dict[str, Any], devices: list[dict[str, Any]], mappings: list[dict[str, Any]],
    usb_models: dict[str, set[str]] | None = None,
) -> tuple[str | None, str]:
    """Catalog model and resolution of one web event (model text and USB code).

    When the assessment leaves the model open, a USB code that names exactly
    one catalog model (``usb_code_models``) resolves it as ``USB_LEARNED``,
    provided the reported model text names that model too; a code alone never
    resolves a model. A code that names several models resolves nothing."""
    assessment = assess_identity(web_installer_identity_event(row), devices, mappings)
    device_id = assessment["canonicalDeviceId"]
    if device_id:
        return device_id, assessment["resolution"]
    if row.get("usb_vendor_id") is not None and row.get("usb_product_id") is not None:
        models = (usb_models or {}).get(f"{row['usb_vendor_id']:04x}:{row['usb_product_id']:04x}", set())
        possible = {c["deviceId"] for c in assessment["candidates"] if not c["conflict"]}
        if len(models) == 1 and row.get("model") and models <= possible:
            return next(iter(models)), "USB_LEARNED"
    return None, "UNRESOLVED"


def _web_installer_period(column: str, since: datetime | None, until: datetime | None) -> tuple[str, list[Any]]:
    """Non-test web installer rows whose ``column`` lies in the period."""
    clauses, values = ["is_test IS NOT TRUE"], []
    if since is not None:
        clauses.append(f"{column} >= %s")
        values.append(since)
    if until is not None:
        clauses.append(f"{column} <= %s")
        values.append(until)
    return " AND ".join(clauses), values

def _overview_bucket_floor(
    value: datetime, bucket: str, *, time_zone: str = "UTC",
) -> datetime:
    value = (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None else value.astimezone(timezone.utc)
    )
    value = value.astimezone(_overview_time_zone(time_zone))
    if bucket == "hour":
        return value.replace(minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    if bucket == "week":
        return (value - timedelta(days=value.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
    if bucket == "month":
        return value.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def _next_overview_bucket(
    value: datetime, bucket: str, *, time_zone: str = "UTC",
) -> datetime:
    value = value.astimezone(_overview_time_zone(time_zone))
    if bucket == "hour":
        return value.astimezone(timezone.utc) + timedelta(hours=1)
    if bucket == "week":
        return value + timedelta(days=7)
    if bucket == "month":
        return value.replace(
            year=value.year + (1 if value.month == 12 else 0),
            month=1 if value.month == 12 else value.month + 1,
        )
    return value + timedelta(days=1)


def _github_snapshot_metadata_complete(snapshot: dict[str, Any]) -> bool:
    """Return whether the post-057 population identity is fully available."""
    return (
        snapshot.get("asset_count") is not None
        and snapshot.get("population_fingerprint") is not None
    )


def _github_snapshot_population_change(
    current: dict[str, Any], previous: dict[str, Any],
) -> bool:
    """Only report a population change when the stored facts confirm one.

    A changed release count is itself a confirmed population change. Asset
    identity changes require both new metadata fields on both observations;
    missing legacy metadata is therefore an unconfirmed comparison, not a
    discontinuity.
    """
    if (
        current.get("release_count") is not None
        and previous.get("release_count") is not None
        and current.get("release_count") != previous.get("release_count")
    ):
        return True
    if not (
        _github_snapshot_metadata_complete(current)
        and _github_snapshot_metadata_complete(previous)
    ):
        return False
    return (
        current.get("asset_count") != previous.get("asset_count")
        or current.get("population_fingerprint")
        != previous.get("population_fingerprint")
    )


def _github_release_identity(item: dict[str, Any]) -> str:
    return str(item.get("release_id") or item.get("id") or item.get("tag") or "")


def _github_release_markers_between(
    markers: list[dict[str, Any]],
    previous_at: datetime | None,
    current_at: datetime,
) -> list[dict[str, Any]]:
    if previous_at is None:
        return []
    if previous_at.tzinfo is None:
        previous_at = previous_at.replace(tzinfo=timezone.utc)
    if current_at.tzinfo is None:
        current_at = current_at.replace(tzinfo=timezone.utc)
    previous_at = previous_at.astimezone(timezone.utc)
    current_at = current_at.astimezone(timezone.utc)
    result: list[dict[str, Any]] = []
    for marker in markers:
        published_at = marker.get("published_at")
        if not isinstance(published_at, datetime):
            continue
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        published_at = published_at.astimezone(timezone.utc)
        if not previous_at < published_at <= current_at:
            continue
        if not _github_release_identity(marker):
            continue
        result.append({
            "id": marker.get("release_id") or marker.get("id"),
            "tag": marker.get("tag") or marker.get("release_tag"),
            "label": marker.get("label") or marker.get("release_label")
            or marker.get("tag") or marker.get("release_tag")
            or marker.get("release_id") or marker.get("id"),
            "published_at": published_at,
        })
    result.sort(key=lambda item: (item["published_at"], _github_release_identity(item)))
    return result


def _fill_overview_trend_buckets(
    rows: list[dict[str, Any]],
    *,
    bucket: str,
    since: datetime,
    until: datetime,
    all_time: bool = False,
    time_zone: str = "UTC",
) -> list[dict[str, Any]]:
    """Fill display-only zero buckets without creating telemetry records."""
    indexed: dict[datetime, dict[str, Any]] = {}
    for row in rows:
        value = row.get("bucket")
        if not isinstance(value, datetime):
            continue
        indexed[_overview_bucket_floor(value, bucket, time_zone=time_zone)] = row
    if not indexed:
        return rows
    start = min(indexed) if all_time else _overview_bucket_floor(
        since, bucket, time_zone=time_zone,
    )
    end = _overview_bucket_floor(until, bucket, time_zone=time_zone)
    result: list[dict[str, Any]] = []
    current = start
    while current <= end:
        existing = indexed.get(current)
        result.append(existing if existing is not None else {
            "bucket": current,
            "success_count": 0,
            "failed_count": 0,
            "custom_count": 0,
            "download_success_count": 0,
            "download_failed_count": 0,
            "map_update_count": 0,
            "map_update_success_count": 0,
            "map_update_failed_count": 0,
        })
        current = _next_overview_bucket(current, bucket, time_zone=time_zone)
    return result


TREND_COUNT_FIELDS = (
    "success_count", "failed_count", "custom_count", "download_success_count", "download_failed_count",
    "map_update_count", "map_update_success_count", "map_update_failed_count",
)


def combine_trend_rows(
    *sources: list[dict[str, Any]], bucket: str, time_zone: str = "UTC",
) -> list[dict[str, Any]]:
    """Sum the per-bucket counts of several trends (app and web) into one."""
    combined: dict[datetime, dict[str, Any]] = {}
    for rows in sources:
        for row in rows:
            value = row.get("bucket")
            if not isinstance(value, datetime):
                continue
            key = _overview_bucket_floor(value, bucket, time_zone=time_zone)
            target = combined.setdefault(key, {"bucket": key, **{field: 0 for field in TREND_COUNT_FIELDS}})
            for field in TREND_COUNT_FIELDS:
                target[field] += int(row.get(field) or 0)
    return [combined[key] for key in sorted(combined)]


def _canonical_map_statistics_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize rows returned by the canonical map-statistics read model."""
    def count(event_type: str, outcome: str) -> int:
        return sum(
            int(row.get("operation_count") or 0)
            for row in rows
            if row.get("event_type") == event_type
            and row.get("outcome") == outcome
        )

    downloads = count("DOWNLOAD_SUCCEEDED", "SUCCEEDED")
    failed_downloads = count("DOWNLOAD_FAILED", "FAILED")
    purposes = {
        purpose: {
            outcome_key: sum(
                int(row.get("operation_count") or 0)
                for row in rows
                if row.get("event_type") == event_type and row.get("outcome") == outcome
                and (row.get("acquisition_purpose") or "unknown") == purpose
            )
            for outcome_key, event_type, outcome in (
                ("succeeded", "DOWNLOAD_SUCCEEDED", "SUCCEEDED"),
                ("failed", "DOWNLOAD_FAILED", "FAILED"),
            )
        }
        for purpose in ("install", "update", "unknown")
    }
    installs = count("INSTALL_SUCCEEDED", "SUCCEEDED")
    failed_installs = count("INSTALL_FAILED", "FAILED")
    successful_updates = count("MAP_UPDATE_SUCCEEDED", "SUCCEEDED")
    failed_updates = count("MAP_UPDATE_FAILED", "FAILED")
    return {
        "completedInstallCount": installs,
        "failedInstallCount": failed_installs,
        "installSuccessRate": (
            installs / (installs + failed_installs) * 100
            if installs + failed_installs else None
        ),
        "completedDownloadCount": downloads,
        "failedDownloadCount": failed_downloads,
        "downloadSuccessRate": (
            downloads / (downloads + failed_downloads) * 100
            if downloads + failed_downloads else None
        ),
        # Downloads include every purpose; this breakdown keeps install,
        # update and unrecorded acquisitions separate (never inferred).
        "downloadPurposes": purposes,
        "completedMapUpdateCount": successful_updates,
        "failedMapUpdateCount": failed_updates,
        "mapUpdateCount": successful_updates + failed_updates,
    }


# Client clocks can run ahead. A reported time more than this tolerance after
# the server received the event is replaced by the receipt time in the
# statistics read model, so KPIs, charts and period filters agree (an event can
# never land in a future chart bucket that the zero-filled trend does not show).
# The stored occurred_at fact is unchanged.
FUTURE_TIMESTAMP_TOLERANCE = "10 minutes"


def _effective_occurred_at_sql(alias: str) -> str:
    return (
        f"CASE WHEN {alias}.occurred_at > {alias}.received_at + interval '{FUTURE_TIMESTAMP_TOLERANCE}' "
        f"THEN {alias}.received_at ELSE {alias}.occurred_at END"
    )


def _prefer_hash_joins(connection: Any) -> None:
    """Steer full-history statistics queries away from nested loops.

    The read models aggregate materialized CTEs whose row counts PostgreSQL
    cannot estimate (it assumes about 200 groups), so it picks nested loops that
    rescan a whole CTE per outer row and grow quadratically with history. This
    transaction-local planner setting changes only the plan, never the result.
    """
    connection.execute("SET LOCAL enable_nestloop = off")


def _skip_jit_compilation(connection: Any) -> None:
    """Keep small Admin statistics reads off PostgreSQL's JIT compiler.

    ``compatibility_model_statistics`` carries a per-aggregate review lookup
    whose estimated cost grows with evidence history far beyond its real
    cost; past ``jit_optimize_above_cost`` the server spends seconds compiling
    LLVM code for a query that runs in milliseconds. Map statistics reads hit
    the same threshold: under ``_prefer_hash_joins`` a join that only a nested
    loop can execute (a date-scoped correlated lookup, or a provider filter
    that leaves a clauseless join) carries the planner's disable cost. This
    transaction-local setting changes only execution strategy, never the result.
    """
    connection.execute("SET LOCAL jit = off")


def _enrich_activity_models(connection, rows):
    """Attach a catalog model only through exact retained diagnostic evidence.

    A diagnostic's missing or conflicting identity is not repaired using names,
    nearby timestamps or another result from the same multi-map operation.
    """
    rows = [dict(row) for row in rows]
    targets = []
    event_types = {'INSTALL_SUCCEEDED','INSTALL_FAILED','MAP_UPDATE_SUCCEEDED','MAP_UPDATE_FAILED'}
    for index, row in enumerate(rows):
        if row.get('event_type') not in event_types:
            continue
        trusted_id = row.get('canonical_device_model_id') if row.get('provider_id') == 'custom' else None
        for field in ('canonical_device_model_id','model','variant','compatibility_identity','case_size_mm','screen_technology','display_type'):
            row[field] = None
        expected = 'SUCCEEDED' if row['event_type'].endswith('_SUCCEEDED') else 'FAILED'
        if row.get('outcome') != expected:
            continue
        try:
            operation = str(UUID(str(row.get('operation_id'))))
        except (ValueError,TypeError,AttributeError):
            operation = None
        if row.get('provider_id') == 'custom':
            if not trusted_id:
                continue
        elif not operation or not row.get('provider_id') or not row.get('region'):
            continue
        targets.append({'index':index,'operation_id':operation,'provider_id':row['provider_id'],
                        'region':row.get('region'),'map_package_id':row.get('map_package_id'),
                        'event_type':row['event_type'],'outcome':row['outcome'],'trusted_model_id':trusted_id,'map_result_index':row.get('map_result_index')})
    if not targets:
        return rows
    matches = connection.execute("""
        /* Exact diagnostic correlation for Activity presentation only. */
        WITH targets AS (
            SELECT * FROM jsonb_to_recordset(%s::jsonb) AS t(
                index integer,operation_id uuid,provider_id text,region text,map_package_id text,
                event_type text,outcome text,trusted_model_id text,map_result_index integer)
        ), candidates AS (
            SELECT t.index,t.outcome AS expected_outcome,d.phase_outcome AS outcome,d.canonical_device_model_id
            FROM targets t
            LEFT JOIN map_package p ON p.id=t.map_package_id AND p.provider_id=t.provider_id
            JOIN compatibility_evidence_event d ON d.operation_id=t.operation_id AND d.provider=t.provider_id
              AND (t.map_result_index IS NULL OR d.map_result_index=t.map_result_index)
              AND (lower(d.region)=lower(t.region) OR (
                lower(t.region) IN (lower(p.region),lower(p.provider_region_id),lower(p.canonical_region_id))
                AND lower(d.region) IN (lower(p.region),lower(p.provider_region_id),lower(p.canonical_region_id))))
            WHERE t.provider_id <> 'custom' AND t.event_type IN ('INSTALL_SUCCEEDED','INSTALL_FAILED')
              AND d.is_local_test IS NOT TRUE AND d.statistics_exclusion_code IS NULL
            UNION ALL
            SELECT t.index,t.outcome,d.outcome,d.canonical_device_model_id
            FROM targets t
            LEFT JOIN map_package p ON p.id=t.map_package_id AND p.provider_id=t.provider_id
            JOIN map_update_diagnostic d ON d.operation_id=t.operation_id AND d.provider=t.provider_id
              AND (lower(d.region)=lower(t.region) OR (
                lower(t.region) IN (lower(p.region),lower(p.provider_region_id),lower(p.canonical_region_id))
                AND lower(d.region) IN (lower(p.region),lower(p.provider_region_id),lower(p.canonical_region_id))))
            WHERE t.provider_id <> 'custom' AND t.event_type IN ('MAP_UPDATE_SUCCEEDED','MAP_UPDATE_FAILED')
              AND d.is_local_test IS FALSE
        ), identities AS (
            SELECT index,min(canonical_device_model_id) AS device_id
            FROM candidates GROUP BY index
            HAVING count(*)=1 AND bool_and(canonical_device_model_id IS NOT NULL AND outcome=expected_outcome)
            UNION ALL
            SELECT index,trusted_model_id FROM targets
            WHERE provider_id='custom' AND trusted_model_id IS NOT NULL
        )
        SELECT i.index,m.id AS canonical_device_model_id,m.model,m.variant,m.case_size_mm,m.screen_technology
        FROM identities i JOIN device_model m ON m.id=i.device_id
    """, (json.dumps(targets),)).fetchall()
    for match in matches:
        row = rows[match['index']]
        for field in ('canonical_device_model_id','model','variant','case_size_mm','screen_technology'):
            row[field] = match[field]
        row['display_type'] = match['screen_technology']
    return rows


# App results split by distribution (contracts/STATISTICS_CONTRACT.md, App and
# App Store): ``app`` is the directly downloaded app, ``appstore`` the Mac App
# Store build; no distribution keeps both.
APP_DISTRIBUTIONS = frozenset({"app", "appstore"})


def _distribution_clauses(filters: dict[str, Any], alias: str) -> list[str]:
    distribution = filters.get("distribution")
    if distribution is None:
        return []
    if distribution not in APP_DISTRIBUTIONS:
        raise ValueError("invalid app distribution")
    test = f"terento_is_app_store_release({alias}.release_label)"
    return [test if distribution == "appstore" else f"NOT {test}"]


# Only the catalog facts identity assessment and statistics exclusion read.
IDENTITY_DEVICE_QUERY = (
    "SELECT id, model, case_size_mm, screen_technology, solar, inreach, "
    "specification_evidence, active, map_capable FROM device_model"
)
IDENTITY_MAPPING_QUERY = (
    "SELECT kind, value, status, device_model_id, source_url, source_version "
    "FROM device_identity_mapping"
)
# USB model codes learned from confirmed watches: an app report whose catalog
# model was resolved (exact match or Identity review) names the model of the
# USB code it reported. Local test reports never teach a code.
LEARNED_USB_QUERY = """
    SELECT DISTINCT lpad(to_hex(usb_vendor_id), 4, '0') || ':' || lpad(to_hex(usb_product_id), 4, '0') AS value,
           canonical_device_model_id AS device_model_id
    FROM compatibility_evidence_event
    WHERE identity_resolution_state = 'RESOLVED' AND canonical_device_model_id IS NOT NULL
      AND is_local_test IS NOT TRUE
"""
# Web installer results per catalog model (contracts/WEB_INSTALLER_STATISTICS_CONTRACT.md):
# counted results only, joined by the resolved catalog model like app evidence.
WEB_MODEL_COUNTS_CTE = """
    web_model_counts AS MATERIALIZED (
        SELECT canonical_device_model_id,
               count(*) FILTER (WHERE operation = 'install') AS web_attempted_install_count,
               count(*) FILTER (WHERE operation = 'install' AND result = 'SUCCEEDED') AS web_successful_install_count,
               count(*) FILTER (WHERE operation = 'install' AND result = 'FAILED') AS web_failed_install_count,
               count(*) FILTER (WHERE operation = 'update' AND result = 'SUCCEEDED') AS web_successful_update_count,
               count(*) FILTER (WHERE operation = 'update' AND result = 'FAILED') AS web_failed_update_count,
               max(occurred_at) FILTER (WHERE operation = 'install' AND result = 'SUCCEEDED') AS web_last_success
        FROM web_installer_map_result
        WHERE canonical_device_model_id IS NOT NULL
        GROUP BY canonical_device_model_id
    )
"""
_WEB_MODEL_COLUMNS = """
    COALESCE(w.web_attempted_install_count, 0) AS web_attempted_install_count,
    COALESCE(w.web_successful_install_count, 0) AS web_successful_install_count,
    COALESCE(w.web_failed_install_count, 0) AS web_failed_install_count,
    COALESCE(w.web_successful_update_count, 0) AS web_successful_update_count,
    COALESCE(w.web_failed_update_count, 0) AS web_failed_update_count,
    w.web_last_success
"""


# The public image of one catalog model: the most exact available asset.
_PUBLIC_DEVICE_ASSET_LATERAL = """
                SELECT da.*
                FROM device_asset AS da
                WHERE da.device_model_id = dm.id
                  AND da.status = 'AVAILABLE'
                ORDER BY
                    CASE da.scope
                        WHEN 'EXACT_VARIANT' THEN 0
                        WHEN 'MODEL_SIZE' THEN 1
                        WHEN 'MODEL' THEN 2
                        WHEN 'FAMILY' THEN 3
                        ELSE 4
                    END,
                    da.updated_at DESC,
                    da.id DESC
                LIMIT 1
"""

class Database:
    def __init__(
        self, dsn: str, connect_timeout_seconds: int = 5, max_concurrent_threads: int = 20,
    ) -> None:
        self.dsn = dsn
        self.connect_timeout_seconds = connect_timeout_seconds
        # Bounds the threads holding connections so a request burst cannot
        # exhaust PostgreSQL max_connections for the API and scheduler.
        self._connection_slots = threading.BoundedSemaphore(max_concurrent_threads)
        self._slot_depth = threading.local()

    @contextmanager
    def connection(self, *, bounded: bool = True) -> Iterator[Any]:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:  # pragma: no cover - exercised in deployment
            raise RuntimeError(
                "psycopg is required for database operations; install project dependencies"
            ) from exc

        # A thread that already holds a slot opens nested connections without
        # waiting on itself; a full pool fails like a connect timeout.
        depth = getattr(self._slot_depth, "value", 0)
        if not bounded:
            # Readiness checks bypass the slots so a slow-query burst cannot fail health.
            with psycopg.connect(
                self.dsn,
                connect_timeout=self.connect_timeout_seconds,
                row_factory=dict_row,
            ) as connection:
                yield connection
            return
        if not depth and not self._connection_slots.acquire(timeout=self.connect_timeout_seconds):
            raise RuntimeError("database connection limit reached")
        self._slot_depth.value = depth + 1
        try:
            with psycopg.connect(
                self.dsn,
                connect_timeout=self.connect_timeout_seconds,
                row_factory=dict_row,
            ) as connection:
                yield connection
        finally:
            self._slot_depth.value = depth
            if not depth:
                self._connection_slots.release()

    def health(self) -> bool:
        with self.connection(bounded=False) as connection:
            # Read-only readiness: never insert synthetic compatibility evidence.
            connection.execute("SET LOCAL statement_timeout = '3000ms'")
            applied = {row["version"] for row in connection.execute(
                "SELECT version FROM schema_migrations"
            ).fetchall()}
            required = {
                path.name.split("_", 1)[0]
                for path in migration_directory().glob("[0-9]*.sql")
            }
            if not required.issubset(applied):
                raise RuntimeError("diagnostic storage migrations are incomplete")
            column = connection.execute("""
                SELECT is_nullable FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'compatibility_evidence_event'
                  AND column_name = 'deletion_token_hash'
            """).fetchone()
            if not column or column["is_nullable"] != "YES":
                raise RuntimeError("diagnostic storage is incompatible with schema v4")
            connection.execute("""
                SELECT event_id, operation_id, app_build, failure_stage, failure_code,
                       native_failure_code, transfer_progress_bucket, identity_resolution_code,
                       deletion_token_hash, release_label, is_local_test
                FROM compatibility_evidence_event WHERE FALSE
            """)
            connection.execute("""
                SELECT event_id, operation_id, provider_id, map_package_id, region,
                       event_type, outcome, occurred_at, app_build,
                       release_label, is_local_test
                FROM map_download_event WHERE FALSE
            """)
        return True

    def record_operational_observation(self, observation: dict[str, Any]) -> bool:
        with self.connection() as connection:
            connection.execute(
                "DELETE FROM operational_observation WHERE received_at < now() - interval '180 days'"
            )
            row = connection.execute(
                """
                INSERT INTO operational_observation (
                    observation_id, kind, component, status, observed_at,
                    source_run_id, source_run_url, commit_sha, release_version,
                    build_number, summary, details
                ) VALUES (
                    %(observation_id)s, %(kind)s, %(component)s, %(status)s,
                    %(observed_at)s, %(source_run_id)s, %(source_run_url)s,
                    %(commit_sha)s, %(release_version)s, %(build_number)s,
                    %(summary)s, %(details)s::jsonb
                )
                ON CONFLICT (observation_id) DO NOTHING
                RETURNING id
                """,
                {**observation, "details": json.dumps(observation.get("details") or {})},
            ).fetchone()
        return row is not None

    def operational_health_snapshot(self) -> dict[str, Any]:
        with self.connection() as connection:
            github_sync = sync_health(connection)
            observations = list(connection.execute(
                """
                SELECT DISTINCT ON (component)
                    observation_id, kind, component, status, observed_at,
                    source_run_id, source_run_url, commit_sha, release_version,
                    build_number, summary, details, received_at
                FROM operational_observation
                ORDER BY component, observed_at DESC, id DESC
                """
            ).fetchall())
            weekly = connection.execute(
                """
                SELECT observation_id, kind, component, status, observed_at,
                       source_run_id, source_run_url, commit_sha, release_version,
                       build_number, summary, details, received_at
                FROM operational_observation
                WHERE kind = 'WEEKLY_TEST'
                ORDER BY observed_at DESC, id DESC
                LIMIT 1
                """
            ).fetchone()
            scheduler = connection.execute(
                """
                SELECT job_name, status, next_run_at, started_at, completed_at,
                       error_summary, updated_at
                FROM scheduler_heartbeat
                WHERE job_name = 'catalog-collector'
                """
            ).fetchone()
        return {
            "githubSync": github_sync,
            "observations": [dict(row) for row in observations],
            "weekly": dict(weekly) if weekly else None,
            "scheduler": dict(scheduler) if scheduler else None,
        }

    def record_scheduler_heartbeat(
        self,
        *,
        status: str,
        next_run_at: datetime | None = None,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        error_summary: str | None = None,
        job_name: str = "catalog-collector",
    ) -> None:
        with self.connection() as connection:
            connection.execute(
                """
                INSERT INTO scheduler_heartbeat (
                    job_name, status, next_run_at, started_at, completed_at,
                    error_summary
                ) VALUES (
                    %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (job_name) DO UPDATE SET
                    status = EXCLUDED.status,
                    next_run_at = COALESCE(EXCLUDED.next_run_at, scheduler_heartbeat.next_run_at),
                    started_at = COALESCE(EXCLUDED.started_at, scheduler_heartbeat.started_at),
                    completed_at = COALESCE(EXCLUDED.completed_at, scheduler_heartbeat.completed_at),
                    error_summary = EXCLUDED.error_summary,
                    updated_at = now()
                """,
                (job_name, status, next_run_at, started_at, completed_at, error_summary),
            )

    def record_github_download_snapshot(
        self,
        *,
        dmg_total: int,
        zip_total: int,
        release_count: int,
        asset_count: int | None = None,
        population_fingerprint: str | None = None,
        observed_at: datetime | None = None,
    ) -> bool:
        """Store one cumulative GitHub release-download observation per hour."""
        for name, value in (
            ("dmg_total", dmg_total), ("zip_total", zip_total),
            ("release_count", release_count), ("asset_count", asset_count),
        ):
            if value is not None and (isinstance(value, bool) or int(value) < 0):
                raise ValueError(f"{name} cannot be negative")
        observed_at = observed_at or datetime.now(timezone.utc)
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=timezone.utc)
        observed_at = observed_at.astimezone(timezone.utc)
        hour_start = observed_at.replace(minute=0, second=0, microsecond=0)
        with self.connection() as connection:
            # Keep concurrent scheduler replicas from making redundant reads
            # and writes while allowing the next cycle to retry immediately.
            acquired = connection.execute(
                "SELECT pg_try_advisory_xact_lock(734820196) AS acquired"
            ).fetchone()["acquired"]
            if not acquired:
                return False
            connection.execute(
                """
                INSERT INTO github_download_snapshot (
                    hour_start, observed_at, dmg_total, zip_total, release_count,
                    asset_count, population_fingerprint
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (hour_start) DO UPDATE SET
                    observed_at = EXCLUDED.observed_at,
                    dmg_total = EXCLUDED.dmg_total,
                    zip_total = EXCLUDED.zip_total,
                    release_count = EXCLUDED.release_count,
                    asset_count = EXCLUDED.asset_count,
                    population_fingerprint = EXCLUDED.population_fingerprint
                WHERE EXCLUDED.observed_at >= github_download_snapshot.observed_at
                """,
                (
                    hour_start, observed_at, int(dmg_total), int(zip_total), int(release_count),
                    int(asset_count) if asset_count is not None else None,
                    population_fingerprint,
                ),
            )
        return True

    def record_github_release_markers(
        self,
        markers: list[dict[str, Any]],
    ) -> int:
        """Retain authoritative release identities independently of snapshots."""
        normalized: list[dict[str, Any]] = []
        for marker in markers:
            if not isinstance(marker, dict):
                raise ValueError("invalid GitHub release marker")
            release_id = str(marker.get("id") or marker.get("tag") or "").strip()
            tag = str(marker.get("tag") or "").strip() or None
            label = str(marker.get("label") or tag or release_id).strip()
            published_at = marker.get("published_at")
            if isinstance(published_at, str):
                try:
                    published_at = datetime.fromisoformat(
                        published_at.replace("Z", "+00:00")
                    )
                except ValueError as exc:
                    raise ValueError("invalid GitHub release marker") from exc
            if not release_id or not label or not isinstance(published_at, datetime):
                raise ValueError("invalid GitHub release marker")
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
            normalized.append({
                "release_id": release_id,
                "release_tag": tag,
                "release_label": label,
                "published_at": published_at.astimezone(timezone.utc),
            })
        with self.connection() as connection:
            for marker in normalized:
                connection.execute(
                    """
                    INSERT INTO github_release_marker (
                        release_id, release_tag, release_label, published_at
                    ) VALUES (%s, %s, %s, %s)
                    ON CONFLICT (release_id) DO UPDATE SET
                        release_tag = EXCLUDED.release_tag,
                        release_label = EXCLUDED.release_label,
                        published_at = EXCLUDED.published_at
                    """,
                    (
                        marker["release_id"], marker["release_tag"],
                        marker["release_label"], marker["published_at"],
                    ),
                )
        return len(normalized)

    # --- App Store statistics (asc_stats.py; Apple's own population) --------

    def app_store_processed_instance_ids(self, versions: dict[tuple[str, str], int] | None = None) -> set[str]:
        """Instances already read by the current parser of their report
        (``versions``: (kind, level) -> parse version, 1 when not named); an
        instance read by an older parser is left out, so it is read again."""
        versions = versions or {}
        with self.connection() as connection:
            rows = connection.execute(
                "SELECT instance_id, report_kind, report_level, parse_version FROM app_store_report_instance"
            ).fetchall()
        return {row["instance_id"] for row in rows
                if int(row["parse_version"]) >= versions.get((row["report_kind"], row["report_level"]), 1)}

    def store_app_store_instance(
        self, *, instance_id: str, kind: str, level: str, processing_date: Any,
        rows: dict[tuple[str, str, str, str, str, str], int], parse_version: int = 1,
    ) -> int | None:
        """Store one processed report instance in one transaction.

        Each day in it replaces that day of the same report when this
        processing date is the same or newer than the stored one; an older
        instance leaves newer days alone. Returns the days replaced, or None
        when the instance was already processed by this parse version or a
        newer one (nothing changes); an instance read by an older parser is
        stored again. ``updates`` rows (App Store Downloads Standard only)
        go to app_store_daily_update, every other metric to
        app_store_daily_metric."""
        metrics = {"engagement": ["impressions", "product_page_views"],
                   "downloads": ["first_time_downloads", "redownloads"]}[kind]
        if level not in ("standard", "detailed"):
            raise ValueError("unknown report level")
        keeps_updates = kind == "downloads" and level == "standard"
        with self.connection() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(734820197)")
            inserted = connection.execute(
                """
                INSERT INTO app_store_report_instance
                    (instance_id, report_kind, report_level, processing_date, row_count, parse_version)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (instance_id) DO UPDATE SET
                    row_count = EXCLUDED.row_count,
                    parse_version = EXCLUDED.parse_version,
                    processed_at = now()
                WHERE app_store_report_instance.parse_version < EXCLUDED.parse_version
                  AND app_store_report_instance.report_kind = EXCLUDED.report_kind
                  AND app_store_report_instance.report_level = EXCLUDED.report_level
                RETURNING instance_id
                """,
                (instance_id, kind, level, processing_date, len(rows), int(parse_version)),
            ).fetchone()
            if inserted is None:
                return None
            by_day: dict[str, list[tuple[tuple[str, str, str, str, str, str], int]]] = {}
            for key, count in rows.items():
                if key[1] not in metrics and not (keeps_updates and key[1] == "updates"):
                    raise ValueError("metric does not belong to this report")
                by_day.setdefault(key[0], []).append((key, count))
            replaced = 0
            for day in sorted(by_day):
                owned = connection.execute(
                    """
                    INSERT INTO app_store_report_day (report_kind, report_level, day, processing_date, instance_id)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (report_kind, report_level, day) DO UPDATE SET
                        processing_date = EXCLUDED.processing_date,
                        instance_id = EXCLUDED.instance_id
                    WHERE EXCLUDED.processing_date >= app_store_report_day.processing_date
                    RETURNING day
                    """,
                    (kind, level, day, processing_date, instance_id),
                ).fetchone()
                if owned is None:
                    continue
                connection.execute(
                    "DELETE FROM app_store_daily_metric WHERE day = %s AND report_level = %s AND metric = ANY(%s)",
                    (day, level, metrics),
                )
                if keeps_updates:
                    connection.execute("DELETE FROM app_store_daily_update WHERE day = %s", (day,))
                for (_, metric, source_type, campaign, territory, device), count in by_day[day]:
                    if metric == "updates":
                        connection.execute(
                            """
                            INSERT INTO app_store_daily_update (day, source_type, territory, device, count)
                            VALUES (%s, %s, %s, %s, %s)
                            """,
                            (day, source_type, territory, device, int(count)),
                        )
                        continue
                    connection.execute(
                        """
                        INSERT INTO app_store_daily_metric
                            (day, report_level, metric, source_type, campaign, territory, device, count)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (day, level, metric, source_type, campaign, territory, device, int(count)),
                    )
                replaced += 1
        return replaced

    def record_app_store_sync(
        self, *, attempted_at: datetime, succeeded: bool, error: str | None, request_state: str | None,
    ) -> None:
        with self.connection() as connection:
            connection.execute(
                """
                INSERT INTO app_store_sync_state (id, last_attempt_at, last_success_at, last_error, request_state)
                VALUES (1, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    last_attempt_at = EXCLUDED.last_attempt_at,
                    last_success_at = COALESCE(EXCLUDED.last_success_at, app_store_sync_state.last_success_at),
                    last_error = EXCLUDED.last_error,
                    request_state = COALESCE(EXCLUDED.request_state, app_store_sync_state.request_state),
                    updated_at = now()
                """,
                (attempted_at, attempted_at if succeeded else None, (error or None) and str(error)[:200], request_state),
            )

    def app_store_sync_state(self) -> dict[str, Any] | None:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT last_attempt_at, last_success_at, last_error, request_state FROM app_store_sync_state WHERE id = 1"
            ).fetchone()
        return dict(row) if row else None

    def app_store_reported_through(self) -> dict[str, Any]:
        """The last day Apple has reported per report (Standard): one day
        before the newest processed processing date."""
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT report_kind, max(processing_date) AS processing_date
                FROM app_store_report_instance
                WHERE report_level = 'standard'
                GROUP BY report_kind
                """
            ).fetchall()
        return {row["report_kind"]: row["processing_date"] - timedelta(days=1) for row in rows if row["processing_date"]}

    def app_store_first_day(self) -> Any:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT min(day) AS day FROM app_store_daily_metric WHERE report_level = 'standard'"
            ).fetchone()
        return row["day"] if row else None

    def app_store_daily(self, level: str, first: Any, last: Any) -> list[dict[str, Any]]:
        """Counts per day, metric, source type and campaign (territories and
        devices summed) for first..last."""
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT day, metric, source_type, campaign, sum(count)::bigint AS count
                FROM app_store_daily_metric
                WHERE report_level = %s AND day BETWEEN %s AND %s
                GROUP BY day, metric, source_type, campaign
                ORDER BY day, metric, source_type, campaign
                """,
                (level, first, last),
            ).fetchall()
        return [dict(row) for row in rows]

    def app_store_download_days(self, first: Any, last: Any) -> dict[Any, int]:
        """First-time downloads plus redownloads per day (Standard)."""
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT day, sum(count)::bigint AS count
                FROM app_store_daily_metric
                WHERE report_level = 'standard' AND metric IN ('first_time_downloads', 'redownloads')
                  AND day BETWEEN %s AND %s
                GROUP BY day
                ORDER BY day
                """,
                (first, last),
            ).fetchall()
        return {row["day"]: int(row["count"]) for row in rows}

    def app_store_update_days(self, first: Any, last: Any) -> dict[Any, int]:
        """Updates (Manual update plus Auto-update, Standard) per day."""
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT day, sum(count)::bigint AS count
                FROM app_store_daily_update
                WHERE day BETWEEN %s AND %s
                GROUP BY day
                ORDER BY day
                """,
                (first, last),
            ).fetchall()
        return {row["day"]: int(row["count"]) for row in rows}

    def app_store_download_total(self) -> int:
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT COALESCE(sum(count), 0)::bigint AS count FROM app_store_daily_metric
                WHERE report_level = 'standard' AND metric IN ('first_time_downloads', 'redownloads')
                """
            ).fetchone()
        return int(row["count"]) if row else 0

    def github_downloads_snapshot(
        self,
        *,
        time_zone: str = "UTC",
        now: datetime | None = None,
        period: str = "24h",
        all_time_grid: str | None = None,
    ) -> dict[str, Any]:
        """Return cumulative totals and observed increases between checks.

        ``all_time_grid`` puts All time on the Dashboard map charts' bucket
        grid instead of the grid of this read model's own observed span.

        The first observation is a baseline. Counter decreases and confirmed
        release or asset-population changes are discontinuities. Legacy rows
        without the post-057 population metadata still provide counter deltas,
        but their population comparison remains unconfirmed. Long gaps and
        intervals crossing the selected period boundary remain visible as
        uncertain; the read model never fabricates zero observations.
        """
        if period not in ADMIN_PERIODS:
            period = "24h"
        # One bucket rule for every Admin trend (map charts use the same grid):
        # Today and 24h hourly, 7d daily, 30d weekly, all time adaptive by
        # observed span.
        bucket = PERIOD_BUCKETS[period]
        now = now or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        now = now.astimezone(timezone.utc)
        # Today starts at local midnight in the selected time zone.
        start = period_start(
            period, now=now, time_zone=time_zone,
        ) or datetime(1970, 1, 1, tzinfo=timezone.utc)
        if period == "24h":
            # Match the map-operation chart's rolling 24-hour window: include
            # the current hour bucket and the bucket at the same hour yesterday.
            # This keeps the visible range aligned when the hour changes instead
            # of anchoring the chart to the calendar day.
            start = start.replace(minute=0, second=0, microsecond=0)
        with self.connection() as connection:
            latest = connection.execute(
                """
                SELECT dmg_total, zip_total, observed_at, release_count,
                       asset_count, population_fingerprint
                FROM github_download_snapshot
                WHERE observed_at <= %s
                ORDER BY observed_at DESC, hour_start DESC
                LIMIT 1
                """, (now,)
            ).fetchone()
            if latest is None:
                return {
                    "hasData": False,
                    "dmgTotal": None,
                    "zipTotal": None,
                    "lastObservedAt": None,
                    "lastSuccessfulObservedAt": None,
                    "trend": [],
                    "bucket": bucket,
                }
            snapshots = connection.execute(
                """
                SELECT hour_start, observed_at, dmg_total, zip_total,
                       release_count, asset_count, population_fingerprint
                FROM github_download_snapshot
                WHERE observed_at <= %s
                ORDER BY observed_at, hour_start
                """, (now,),
            ).fetchall()
            release_markers = connection.execute(
                """
                SELECT release_id, release_tag, release_label, published_at
                FROM github_release_marker
                ORDER BY published_at, release_id
                """
            ).fetchall()
        observations = [
            dict(row) for row in snapshots
            if isinstance(row.get("observed_at"), datetime)
        ]
        authoritative_markers = [dict(row) for row in release_markers]
        if period == "all" and all_time_grid in {"day", "week", "month"}:
            bucket = all_time_grid
        elif period == "all" and observations:
            bucket = all_time_bucket(now - observations[0]["observed_at"].astimezone(timezone.utc))
        period_observations = [row for row in observations if row["observed_at"] >= start]
        first_period_index = observations.index(period_observations[0]) if period_observations else len(observations)
        raw_trend: list[dict[str, Any]] = []
        for index, current in enumerate(period_observations, start=first_period_index):
            previous = observations[index - 1] if index > 0 else None
            item = {
                # The 24-hour chart is hourly even when the stored observation
                # arrived mid-hour. Keep observed_at for exact tooltip/a11y
                # context, but never let minutes create another x position.
                "bucket": (
                    current.get("hour_start")
                    or _overview_bucket_floor(current["observed_at"], "hour", time_zone=time_zone)
                    if bucket == "hour" else
                    _overview_bucket_floor(current["observed_at"], bucket, time_zone=time_zone)
                ),
                "previous_observed_at": previous["observed_at"] if previous is not None else None,
                "observed_at": current["observed_at"],
                "state": "baseline",
                "dmg_count": None,
                "zip_count": None,
                "confidence": "baseline",
                "population_comparability": "baseline",
                "release_markers": _github_release_markers_between(
                    authoritative_markers,
                    previous["observed_at"] if previous is not None else None,
                    current["observed_at"],
                ),
            }
            if previous is None:
                raw_trend.append(item)
                continue
            dmg_delta = int(current["dmg_total"]) - int(previous["dmg_total"])
            zip_delta = int(current["zip_total"]) - int(previous["zip_total"])
            population_changed = _github_snapshot_population_change(current, previous)
            if dmg_delta < 0 or zip_delta < 0 or population_changed:
                reason = "counter_decrease" if dmg_delta < 0 or zip_delta < 0 else "population_change"
                raw_trend.append(item | {
                    "state": "discontinuity",
                    "confidence": "discontinuity",
                    "population_comparability": "changed",
                    "discontinuity_reason": reason,
                    "contains_discontinuity": True,
                    "discontinuity_count": 1,
                })
                continue
            item["dmg_count"] = dmg_delta
            item["zip_count"] = zip_delta
            item["state"] = "observed_zero" if dmg_delta == 0 and zip_delta == 0 else "observed_increase"
            comparable = (
                _github_snapshot_metadata_complete(current)
                and _github_snapshot_metadata_complete(previous)
            )
            item["confidence"] = "verified" if comparable else "legacy"
            item["population_comparability"] = "verified" if comparable else "unconfirmed"
            item["legacy"] = not comparable
            if previous["observed_at"] < start:
                item["state"] = "period_boundary"
                item["uncertain"] = True
            elif (
                (
                    current.get("hour_start") is not None
                    and previous.get("hour_start") is not None
                    and current["hour_start"] - previous["hour_start"] > timedelta(hours=1)
                )
                or current["observed_at"] - previous["observed_at"] > timedelta(hours=1, minutes=30)
            ):
                item["state"] = "gap"
                item["uncertain"] = True
            raw_trend.append(item)

        if bucket == "hour":
            filled = raw_trend
        else:
            aggregated: dict[datetime, dict[str, Any]] = {}
            for row in raw_trend:
                target = aggregated.setdefault(row["bucket"], {
                    "bucket": row["bucket"],
                    "previous_observed_at": row.get("previous_observed_at"),
                    "observed_at": row["observed_at"],
                    "dmg_count": None, "zip_count": None, "states": [],
                    "release_markers": [],
                    "discontinuity_reasons": [],
                })
                previous_observed_at = row.get("previous_observed_at")
                if previous_observed_at is not None and (
                    target["previous_observed_at"] is None
                    or previous_observed_at < target["previous_observed_at"]
                ):
                    target["previous_observed_at"] = previous_observed_at
                target["observed_at"] = max(target["observed_at"], row["observed_at"])
                target["states"].append(row["state"])
                target["release_markers"].extend(row.get("release_markers") or [])
                if row.get("discontinuity_reason"):
                    target["discontinuity_reasons"].append(row["discontinuity_reason"])
                if row["dmg_count"] is not None:
                    target["dmg_count"] = (
                        row["dmg_count"]
                        if target["dmg_count"] is None
                        else target["dmg_count"] + row["dmg_count"]
                    )
                if row["zip_count"] is not None:
                    target["zip_count"] = (
                        row["zip_count"]
                        if target["zip_count"] is None
                        else target["zip_count"] + row["zip_count"]
                    )
                if row.get("uncertain"):
                    target["uncertain"] = True
                if row.get("legacy"):
                    target["legacy"] = True
                if row.get("confidence") == "discontinuity":
                    target["unknown_interval_count"] = target.get("unknown_interval_count", 0) + 1
            filled = []
            for row in sorted(aggregated.values(), key=lambda value: value["observed_at"]):
                states = row.pop("states")
                seen_release_ids: set[str] = set()
                unique_release_markers: list[dict[str, Any]] = []
                for marker in row.get("release_markers", []):
                    identity = _github_release_identity(marker)
                    if not identity or identity in seen_release_ids:
                        continue
                    seen_release_ids.add(identity)
                    unique_release_markers.append(marker)
                row["release_markers"] = unique_release_markers
                reasons = list(dict.fromkeys(row.pop("discontinuity_reasons", [])))
                if reasons:
                    row["discontinuity_reason"] = reasons[0] if len(reasons) == 1 else "mixed"
                has_known_counts = row["dmg_count"] is not None or row["zip_count"] is not None
                has_unknown_intervals = bool(row.get("unknown_interval_count")) or "discontinuity" in states
                row["contains_discontinuity"] = has_unknown_intervals
                row["discontinuity_count"] = row.get("unknown_interval_count", 0)
                row["partial"] = bool(row.get("uncertain")) or has_unknown_intervals
                all_baseline = states and all(state == "baseline" for state in states)
                if all_baseline:
                    row["population_comparability"] = "baseline"
                    row["confidence"] = "baseline"
                elif not has_known_counts and "discontinuity" in states:
                    row["population_comparability"] = "changed"
                    row["confidence"] = "discontinuity"
                elif has_unknown_intervals:
                    row["population_comparability"] = (
                        "unconfirmed" if row.get("legacy") else "mixed"
                    )
                    row["confidence"] = "legacy" if row.get("legacy") else "partial"
                elif row.get("legacy"):
                    row["population_comparability"] = "unconfirmed"
                    row["confidence"] = "legacy"
                else:
                    row["population_comparability"] = "verified"
                    row["confidence"] = "partial" if row.get("uncertain") else "verified"
                if has_known_counts:
                    if has_unknown_intervals:
                        row["state"] = "partial"
                    else:
                        row["state"] = (
                            "gap" if "gap" in states else
                            "period_boundary" if "period_boundary" in states else
                            "observed_zero" if states and all(state == "observed_zero" for state in states)
                            else "observed_increase"
                        )
                else:
                    row["state"] = (
                        "discontinuity" if "discontinuity" in states else
                        "baseline" if states and all(state == "baseline" for state in states) else
                        "gap" if "gap" in states else
                        "baseline"
                    )
                filled.append(row)
        return {
            "hasData": True,
            "dmgTotal": int(latest["dmg_total"]),
            "zipTotal": int(latest["zip_total"]),
            "lastObservedAt": latest["observed_at"],
            "lastSuccessfulObservedAt": latest["observed_at"],
            "trend": filled,
            "bucket": bucket,
        }

    def insert_compatibility_event(self, event: dict[str, Any]) -> bool:
        if event.get("operationKind") == "update":
            # Intentionally separate: update evidence cannot enter any install aggregate.
            with self.connection() as connection:
                devices = list(connection.execute(IDENTITY_DEVICE_QUERY).fetchall())
                mappings = list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall())
                assessment = assess_identity(event, devices, mappings)
                return connection.execute("""INSERT INTO map_update_diagnostic
                    (event_id,operation_id,occurred_at,provider,region,outcome,payload,is_local_test,
                     canonical_device_model_id,identity_assessment)
                    VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING RETURNING event_id""",
                    (event['id'],event['operationId'],event['timestamp'],event['provider'],event['region'],event['phaseOutcome'],
                     json.dumps(event),is_local_release_label(event.get('releaseLabel')),
                     assessment['canonicalDeviceId'],json.dumps(assessment))).fetchone() is not None
        validate_event_contexts(event)
        query = """
            INSERT INTO compatibility_evidence_event (
                event_id, occurred_at, model, compatibility_identity, variant, case_size_mm,
                display_type, canonical_device_model_id, identity_resolution_state,
                family, firmware_version,
                usb_vendor_id, usb_product_id, transport, provider, region,
                map_release, terento_version, macos_version, phase_outcome,
                automatic_finishing_result, reconnect_verified, map_visible_after_reconnect,
                error_category, deletion_token_hash, operation_id, map_result_index,
                selected_map_count, app_build, release_label, failure_stage, failure_code,
                native_failure_code, write_started, remote_object_created,
                cleanup_attempted, cleanup_succeeded, transfer_progress_bucket,
                raw_mtp_model, identity_resolution_code, is_local_test,
                garmin_model_description, garmin_model_part_number, identity_assessment,
                failure_context, original_failure_context, inventory_metrics,
                statistics_exclusion_code, statistics_exclusion_reason, security_issue_code,
                schema_version
            ) VALUES (
                %(id)s, %(timestamp)s, %(model)s, %(compatibilityIdentity)s, %(variant)s, %(caseSizeMm)s,
                %(displayType)s, %(canonicalDeviceId)s, %(identityResolutionState)s,
                %(family)s, %(firmwareVersion)s,
                %(usbVendorID)s, %(usbProductID)s, %(transport)s, %(provider)s, %(region)s,
                %(mapRelease)s, %(terentoVersion)s, %(macOSVersion)s, %(phaseOutcome)s,
                %(automaticFinishingResult)s, %(reconnectVerified)s, %(mapVisibleAfterReconnect)s,
                %(errorCategory)s, %(deletionTokenHash)s, %(operationId)s, %(mapResultIndex)s,
                %(selectedMapCount)s, %(appBuild)s, %(releaseLabel)s, %(failureStage)s,
                %(failureCode)s, %(nativeFailureCode)s, %(writeStarted)s,
                %(remoteObjectCreated)s, %(cleanupAttempted)s, %(cleanupSucceeded)s,
                %(transferProgressBucket)s, %(rawMTPModel)s, %(identityResolutionCode)s,
                %(isLocalTest)s, %(garminModelDescription)s, %(garminModelPartNumber)s, %(identityAssessment)s::jsonb,
                %(failureContext)s::jsonb, %(originalFailureContext)s::jsonb, %(inventoryMetrics)s::jsonb,
                %(statisticsExclusionCode)s, %(statisticsExclusionReason)s, %(securityIssueCode)s,
                %(schemaVersion)s
            ) ON CONFLICT (event_id) DO NOTHING
            RETURNING event_id
        """
        if any(
            key in event
            for key in (
                "optionalComponentSelected", "optionalComponentOutcome",
                "optionalComponentFailureStage", "optionalComponentFailureCode",
                "optionalComponentNativeFailureCode",
            )
        ):
            query = query.replace(
                "cleanup_attempted, cleanup_succeeded, transfer_progress_bucket,\n                raw_mtp_model",
                "cleanup_attempted, cleanup_succeeded, transfer_progress_bucket,\n                optional_component_selected, optional_component_outcome,\n                optional_component_failure_stage, optional_component_failure_code,\n                optional_component_native_failure_code, raw_mtp_model",
            ).replace(
                "%(remoteObjectCreated)s, %(cleanupAttempted)s, %(cleanupSucceeded)s,\n                %(transferProgressBucket)s, %(rawMTPModel)s",
                "%(remoteObjectCreated)s, %(cleanupAttempted)s, %(cleanupSucceeded)s,\n                %(transferProgressBucket)s, %(optionalComponentSelected)s,\n                %(optionalComponentOutcome)s, %(optionalComponentFailureStage)s,\n                %(optionalComponentFailureCode)s, %(optionalComponentNativeFailureCode)s,\n                %(rawMTPModel)s",
            )
        values = {
            **event,
            "failureContext": json.dumps(event['failureContext']) if event.get('failureContext') is not None else None,
            "originalFailureContext": json.dumps(event['originalFailureContext']) if event.get('originalFailureContext') is not None else None,
            "inventoryMetrics": json.dumps(event['inventoryMetrics']) if event.get('inventoryMetrics') is not None else None,
            # Swift Codable omits nil optional fields. PostgreSQL still needs
            # explicit NULL parameters for the named placeholders below.
            "family": event.get("family"),
            "firmwareVersion": event.get("firmwareVersion"),
            "compatibilityIdentity": event.get("compatibilityIdentity") or event["model"],
            "variant": event.get("variant"),
            "caseSizeMm": event.get("caseSizeMm"),
            "displayType": event.get("displayType"),
            "canonicalDeviceId": event.get("canonicalDeviceId"),
            "reconnectVerified": bool(event.get("reconnectVerified", False)),
            "mapVisibleAfterReconnect": bool(event.get("mapVisibleAfterReconnect", False)),
            "errorCategory": event.get("errorCategory"),
            "deletionTokenHash": self._token_hash(event.get("deletionToken")),
            "operationId": event.get("operationId"),
            "mapResultIndex": event.get("mapResultIndex"),
            "selectedMapCount": event.get("selectedMapCount"),
            "appBuild": event.get("appBuild"),
            "releaseLabel": event.get("releaseLabel"),
            "failureStage": event.get("failureStage"),
            "failureCode": event.get("failureCode"),
            "nativeFailureCode": event.get("nativeFailureCode"),
            "writeStarted": event.get("writeStarted"),
            "remoteObjectCreated": event.get("remoteObjectCreated"),
            "cleanupAttempted": event.get("cleanupAttempted"),
            "cleanupSucceeded": event.get("cleanupSucceeded"),
            "transferProgressBucket": event.get("transferProgressBucket"),
            "optionalComponentSelected": event.get("optionalComponentSelected"),
            "optionalComponentOutcome": event.get("optionalComponentOutcome"),
            "optionalComponentFailureStage": event.get("optionalComponentFailureStage"),
            "optionalComponentFailureCode": event.get("optionalComponentFailureCode"),
            "optionalComponentNativeFailureCode": event.get("optionalComponentNativeFailureCode"),
            "garminModelDescription": event.get("garminModelDescription"),
            "garminModelPartNumber": event.get("garminModelPartNumber"),
            "rawMTPModel": event.get("rawMTPModel"),
            "identityResolutionCode": event.get("identityResolutionCode"),
            "isLocalTest": is_local_release_label(event.get("releaseLabel")),
            "statisticsExclusionCode": None,
            "statisticsExclusionReason": None,
            "securityIssueCode": None,
            "schemaVersion": event.get("schemaVersion"),
        }
        with self.connection() as connection:
            devices = list(connection.execute(IDENTITY_DEVICE_QUERY).fetchall())
            mappings = list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall())
            assessment = assess_identity(event, devices, mappings)
            values["canonicalDeviceId"] = assessment["canonicalDeviceId"]
            values["identityResolutionState"] = assessment["state"]
            values["identityAssessment"] = json.dumps(assessment)
            classification = classify_compatibility_event(event, devices, assessment)
            if classification:
                values["statisticsExclusionCode"] = classification.get("statisticsExclusionCode")
                values["statisticsExclusionReason"] = classification.get("reason")
                values["securityIssueCode"] = classification.get("securityIssueCode")
            inserted_row = connection.execute(query, values).fetchone()
            inserted = inserted_row is not None
            if inserted and classification:
                connection.execute(
                    """
                    INSERT INTO statistics_exclusion_audit (
                        stream, event_id, exclusion_code, reason,
                        security_issue_code, source
                    ) VALUES ('compatibility', %s, %s, %s, %s, 'server-classifier')
                    ON CONFLICT DO NOTHING
                    """,
                    (
                        event["id"],
                        classification.get("statisticsExclusionCode") or "SECURITY_REVIEW_REQUIRED",
                        classification["reason"],
                        classification.get("securityIssueCode"),
                    ),
                )
        return inserted

    def prune_compatibility_events(self) -> int:
        with self.connection() as connection:
            connection.execute("DELETE FROM map_update_diagnostic WHERE received_at < now() - interval '24 months'")
            # App funnel events follow the same 24-month receipt-time retention.
            connection.execute("DELETE FROM app_funnel_event WHERE received_at < now() - interval '24 months'")
            # Map download events keep 24 months of occurrence history.
            connection.execute("DELETE FROM map_download_event WHERE occurred_at < now() - interval '24 months'")
            # Web installer events and relay jobs: the same 24-month retention.
            connection.execute("DELETE FROM web_installer_event WHERE received_at < now() - interval '24 months'")
            connection.execute("DELETE FROM web_installer_relay_job WHERE received_at < now() - interval '24 months'")
            # Support reports are kept 12 months after receipt, whatever their status.
            connection.execute("DELETE FROM support_report WHERE received_at < now() - interval '12 months'")
            result = connection.execute(
                "DELETE FROM compatibility_evidence_event WHERE received_at < now() - interval '24 months'"
            )
        return int(result.rowcount)

    @staticmethod
    def _token_hash(token: str | None) -> str | None:
        if not token:
            return None
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def compatibility_statistics(self) -> list[dict[str, Any]]:
        query = "SELECT * FROM compatibility_model_statistics ORDER BY model"
        with self.connection() as connection:
            _skip_jit_compilation(connection)
            return list(connection.execute(query).fetchall())

    def compatibility_diagnostic_population(self) -> list[dict[str, Any]]:
        """Full narrow diagnostic population; aggregated on server, never sent to clients.

        Uses the same population as the compatibility statistics view:
        local-test and statistics-excluded (for example OUT_OF_SCOPE_PREWRITE)
        evidence never enters attempts, failures or identity-pending counts.
        """
        with self.connection() as connection:
            return list(connection.execute("""
                SELECT event_id, operation_id, map_result_index,
                       CASE WHEN operation_id IS NOT NULL AND map_result_index IS NOT NULL
                            THEN 'result:' || operation_id::text || ':' || map_result_index::text
                            ELSE COALESCE(operation_id::text, 'legacy:' || event_id::text) END AS operation_key,
                       canonical_device_model_id, compatibility_identity, model,
                       diagnostic_status, identity_resolution_state, phase_outcome,
                       automatic_finishing_result, write_started, app_build, release_label,
                       failure_stage, failure_code, schema_version
                FROM compatibility_evidence_event
                WHERE is_local_test IS NOT TRUE
                  AND statistics_exclusion_code IS NULL
            """).fetchall())

    def compatibility_operation_details(self, limit: int = 500) -> list[dict[str, Any]]:
        return self._compatibility_operation_details("ACTIVE", limit)

    def compatibility_issue_queue_operations(self) -> list[dict[str, Any]]:
        """Return the active results that carry a GitHub issue link for the review queue."""
        return self._compatibility_operation_details("ACTIVE", None, exclude_statistics=True, issue_only=True)

    def compatibility_resolved_operation_details(self, limit: int = 500) -> list[dict[str, Any]]:
        return self._compatibility_operation_details("RESOLVED", limit)

    def web_installer_usb_models(self) -> dict[str, set[str]]:
        """``usb_code_models`` of the current catalog mappings and learned codes."""
        with self.connection() as connection:
            return usb_code_models(list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall()),
                                   list(connection.execute(LEARNED_USB_QUERY).fetchall()))

    def identity_catalog(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Catalog devices and identity mappings for assessing several result sets in one request."""
        with self.connection() as connection:
            return (list(connection.execute(IDENTITY_DEVICE_QUERY).fetchall()),
                    list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall()))

    def compatibility_identity_details(self, diagnostic_status: str, *, device_id: str = "", identity: str | list[str] = "", catalog: tuple[list[dict[str, Any]], list[dict[str, Any]]] | None = None) -> list[dict[str, Any]]:
        if not device_id and not identity:
            raise ValueError("Diagnostic identity is required")
        return self._compatibility_operation_details(
            diagnostic_status, None, device_id=device_id, identity=identity,
            exclude_statistics=True, catalog=catalog,
        )

    def _compatibility_operation_details(self, diagnostic_status: str, limit: int | None, *, device_id: str = "", identity: str | list[str] = "", exclude_statistics: bool = False, issue_only: bool = False, operation_keys: list[str] | None = None, catalog: tuple[list[dict[str, Any]], list[dict[str, Any]]] | None = None) -> list[dict[str, Any]]:
        limit_clause = "LIMIT %s" if limit is not None else ""
        identity_clause = ""
        scope_values = []
        if operation_keys is not None:
            identity_clause = " AND COALESCE(operation_id::text, 'legacy:' || event_id::text) = ANY(%s)"
            scope_values = [operation_keys]
        elif device_id:
            identity_clause = " AND canonical_device_model_id = %s"
            scope_values = [device_id]
        elif identity:
            # A list reads several reported identities in one query.
            identity_clause = (" AND canonical_device_model_id IS NULL AND COALESCE(NULLIF(trim(compatibility_identity), ''), model, 'Unknown') "
                               + ("= ANY(%s)" if isinstance(identity, list) else "= %s"))
            scope_values = [identity]
        statistics_clause = " AND statistics_exclusion_code IS NULL" if exclude_statistics else ""
        if issue_only:
            statistics_clause += " AND linked_github_issue IS NOT NULL AND diagnostic_workflow_status <> 'PLANNED'"
        query = """
            SELECT
                CASE
                    WHEN operation_id IS NOT NULL AND map_result_index IS NOT NULL
                        THEN 'result:' || operation_id::text || ':' || map_result_index::text
                    ELSE COALESCE(operation_id::text, 'legacy:' || event_id::text)
                END AS operation_key,
                operation_id, event_id, occurred_at, model, compatibility_identity,
                variant, firmware_version, provider, region, map_release, terento_version,
                app_build, release_label, schema_version, map_result_index, selected_map_count,
                phase_outcome, automatic_finishing_result, failure_stage, failure_code, native_failure_code,
                failure_context, original_failure_context, inventory_metrics,
                write_started,
                remote_object_created,
                cleanup_attempted,
                cleanup_succeeded, transfer_progress_bucket,
                optional_component_selected, optional_component_outcome,
                optional_component_failure_stage, optional_component_failure_code,
                optional_component_native_failure_code,
                error_category, transport,
                raw_mtp_model, identity_resolution_code,
                garmin_model_description, garmin_model_part_number, identity_assessment,
                (SELECT a.assessment FROM compatibility_identity_resolution_audit a
                 WHERE a.event_id=compatibility_evidence_event.event_id ORDER BY a.id DESC LIMIT 1) AS identity_decision,
                usb_vendor_id, usb_product_id, case_size_mm, display_type,
                diagnostic_status, diagnostic_workflow_status, planned_version, planned_note,
                resolution_code, resolution_reason,
                resolution_note, resolved_at, resolved_by, linked_github_issue,
                admin_user.username AS resolved_by_username,
                identity_resolution_state, canonical_device_model_id,
                statistics_exclusion_code, statistics_exclusion_reason, security_issue_code
            FROM compatibility_evidence_event
            LEFT JOIN admin_user ON admin_user.id = compatibility_evidence_event.resolved_by
            WHERE diagnostic_status = %s
              AND is_local_test IS NOT TRUE
        """ + statistics_clause + identity_clause + """
            ORDER BY occurred_at DESC, operation_key, map_result_index NULLS FIRST
        """ + limit_clause
        with self.connection() as connection:
            parameters = tuple([diagnostic_status] + scope_values + ([limit] if limit is not None else []))
            rows = list(connection.execute(query, parameters).fetchall())
            if rows:
                devices, mappings = catalog or (
                    list(connection.execute(IDENTITY_DEVICE_QUERY).fetchall()),
                    list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall()),
                )
                corrections_by_event: dict[Any, list[dict[str, Any]]] = {}
                for correction in connection.execute("SELECT * FROM device_identity_source_correction WHERE event_id = ANY(%s) ORDER BY id", ([row["event_id"] for row in rows],)).fetchall():
                    corrections_by_event.setdefault(correction["event_id"], []).append(correction)
                for row in rows:
                    row["identity_source_corrections"] = corrections_by_event.get(row["event_id"], [])
                    event = apply_corrections(self._identity_event(row), row["identity_source_corrections"])
                    row["current_identity_assessment"] = assess_identity(event, devices, mappings)
            return rows

    def public_compatibility_statistics(self, limit: int) -> list[dict[str, Any]]:
        query = "WITH " + WEB_MODEL_COUNTS_CTE + """
            SELECT public_display_name AS model,
                   model AS canonical_model,
                   compatibility_identity,
                   variant,
                   case_size_mm,
                   display_type,
                   canonical_device_model_id,
                   attempted_install_count,
                   successful_install_count,
                   reconnect_verified_install_count,
                   failed_install_count,
                   success_rate,
                   calculated_status,
                   last_success,
                   last_evidence,
                   recognized_map_capable_evidence,
                   """ + _WEB_MODEL_COLUMNS + """
            FROM compatibility_model_statistics AS s
            LEFT JOIN web_model_counts AS w USING (canonical_device_model_id)
            WHERE public_statistics_enabled = true
              AND review_status = 'APPROVED'
              AND (
                  calculated_status IN ('TESTING', 'TESTED', 'SUPPORTED', 'VERIFIED')
                  OR successful_install_count > 0
              )
            ORDER BY successful_install_count + COALESCE(w.web_successful_install_count, 0) DESC,
                     attempted_install_count + COALESCE(w.web_attempted_install_count, 0) DESC, public_display_name
            LIMIT %s
        """
        with self.connection() as connection:
            return list(connection.execute(query, (limit,)).fetchall())

    def public_compatibility_models(self, limit: int) -> list[dict[str, Any]]:
        """Return an additive, evidence-first public model projection.

        This deliberately does not replace ``public_compatibility_statistics``
        because the latter is consumed by existing native/web clients.
        """
        query = "WITH " + WEB_MODEL_COUNTS_CTE + """, published_device_reviews AS (
                SELECT device_model_id, public_display_name
                FROM compatibility_model_review
                WHERE device_model_id IS NOT NULL
                  AND review_status = 'APPROVED'
                  AND public_statistics_enabled = true
            )
            SELECT * FROM (
            SELECT
                s.public_display_name AS model,
                s.model AS evidence_model,
                s.compatibility_identity,
                COALESCE(NULLIF(dm.variant, ''), s.variant) AS variant,
                COALESCE(dm.case_size_mm, s.case_size_mm) AS case_size_mm,
                s.display_type,
                s.canonical_device_model_id,
                s.attempted_install_count,
                s.successful_install_count,
                s.reconnect_verified_install_count,
                s.failed_install_count,
                s.success_rate,
                s.calculated_status,
                s.last_success,
                s.last_evidence,
                s.recognized_map_capable_evidence,
                dm.family_id,
                f.canonical_name AS family,
                f.name AS family_name,
                dm.canonical_model,
                dm.screen_technology, dm.solar, dm.inreach,
                dm.model AS catalog_model,
                dm.variant AS catalog_variant,
                dm.source_image_url,
                asset.asset_type,
                asset.status AS asset_status,
                asset.url AS asset_url,
                asset.scope AS asset_scope,
                asset.sha256 AS asset_sha256,
                asset.mime_type AS asset_mime_type,
                asset.width AS asset_width,
                asset.height AS asset_height,
                asset.asset_version,
                asset.source_type AS asset_source_type,
                asset.source_brand AS asset_source_brand,
                asset.attribution_required AS asset_attribution_required,
                asset.storage_key AS asset_storage_key,
                """ + _WEB_MODEL_COLUMNS + """
            FROM compatibility_model_statistics AS s
            LEFT JOIN web_model_counts AS w
                ON w.canonical_device_model_id = s.canonical_device_model_id
            LEFT JOIN device_model AS dm
                ON dm.id = s.canonical_device_model_id
            LEFT JOIN device_family AS f
                ON f.id = dm.family_id
            LEFT JOIN LATERAL (""" + _PUBLIC_DEVICE_ASSET_LATERAL + """) AS asset ON TRUE
            WHERE (
                  (s.public_statistics_enabled = true AND s.review_status = 'APPROVED')
                  OR (s.canonical_device_model_id IS NOT NULL AND EXISTS (
                      SELECT 1 FROM published_device_reviews AS pd
                      WHERE pd.device_model_id = s.canonical_device_model_id))
              )
              AND (
                  s.calculated_status IN ('TESTING', 'TESTED', 'SUPPORTED', 'VERIFIED')
                  OR s.successful_install_count > 0
                  OR COALESCE(w.web_successful_install_count, 0) > 0
              )
            UNION ALL
            -- A model published before its first app install (migration 102):
            -- web installer successes only, app parts zero.
            SELECT
                COALESCE(NULLIF(pd.public_display_name, ''), dm.model) AS model,
                dm.model AS evidence_model,
                NULL::text AS compatibility_identity,
                NULLIF(dm.variant, '') AS variant,
                dm.case_size_mm,
                dm.display_type,
                dm.id AS canonical_device_model_id,
                0::bigint AS attempted_install_count,
                0::bigint AS successful_install_count,
                0::bigint AS reconnect_verified_install_count,
                0::bigint AS failed_install_count,
                NULL::numeric AS success_rate,
                terento_compatibility_status(0, dm.map_capable IS TRUE) AS calculated_status,
                NULL::timestamptz AS last_success,
                w.web_last_success AS last_evidence,
                (dm.map_capable IS TRUE) AS recognized_map_capable_evidence,
                dm.family_id,
                f.canonical_name AS family,
                f.name AS family_name,
                dm.canonical_model,
                dm.screen_technology, dm.solar, dm.inreach,
                dm.model AS catalog_model,
                dm.variant AS catalog_variant,
                dm.source_image_url,
                asset.asset_type,
                asset.status AS asset_status,
                asset.url AS asset_url,
                asset.scope AS asset_scope,
                asset.sha256 AS asset_sha256,
                asset.mime_type AS asset_mime_type,
                asset.width AS asset_width,
                asset.height AS asset_height,
                asset.asset_version,
                asset.source_type AS asset_source_type,
                asset.source_brand AS asset_source_brand,
                asset.attribution_required AS asset_attribution_required,
                asset.storage_key AS asset_storage_key,
                """ + _WEB_MODEL_COLUMNS + """
            FROM published_device_reviews AS pd
            JOIN device_model AS dm ON dm.id = pd.device_model_id
            JOIN web_model_counts AS w ON w.canonical_device_model_id = dm.id
            LEFT JOIN device_family AS f ON f.id = dm.family_id
            LEFT JOIN LATERAL (""" + _PUBLIC_DEVICE_ASSET_LATERAL + """) AS asset ON TRUE
            WHERE w.web_successful_install_count > 0
              AND NOT EXISTS (
                  SELECT 1 FROM compatibility_model_statistics AS app
                  WHERE app.canonical_device_model_id = dm.id
              )
            ) AS public_rows
            ORDER BY successful_install_count + web_successful_install_count DESC,
                     attempted_install_count + web_attempted_install_count DESC,
                     model
            LIMIT %s
        """
        with self.connection() as connection:
            return list(connection.execute(query, (limit,)).fetchall())

    def admin_review_summary(self) -> dict[str, Any]:
        """Return active review-task counts, grouped at operation level.

        A failed diagnostic and its linked GitHub issue are alternative task
        states for one operation. Identity review is an additional task (app
        operations plus counted web installs with no model), while
        publication review is counted per model. Resolved evidence is excluded.
        """
        query = """
            WITH """ + INSTALLATION_PROBLEM_OPERATIONS_CTE + """, """ + WEB_MODEL_COUNTS_CTE + """,
            published_device_reviews AS (
                SELECT device_model_id FROM compatibility_model_review
                WHERE device_model_id IS NOT NULL
                  AND review_status = 'APPROVED' AND public_statistics_enabled = true
            ), publication_reviews AS (
                -- App models with a success from the app or the web installer, and
                -- models with web installer successes only (migration 102).
                SELECT (
                    SELECT count(*)
                    FROM compatibility_model_statistics AS s
                    LEFT JOIN web_model_counts AS w
                      ON w.canonical_device_model_id = s.canonical_device_model_id
                    WHERE s.canonical_device_model_id IS NOT NULL
                      AND (
                          s.calculated_status IN ('TESTED', 'SUPPORTED', 'VERIFIED')
                          OR s.successful_install_count > 0
                          OR COALESCE(w.web_successful_install_count, 0) > 0
                      )
                      AND (
                          s.review_status = 'PENDING'
                          OR (s.review_status = 'APPROVED' AND s.public_statistics_enabled = false)
                      )
                      AND s.canonical_device_model_id NOT IN (SELECT device_model_id FROM published_device_reviews)
                ) + (
                    SELECT count(*)
                    FROM web_model_counts AS w
                    JOIN device_model AS dm ON dm.id = w.canonical_device_model_id
                    WHERE w.web_successful_install_count > 0
                      AND dm.manufacturer = 'Garmin'
                      AND dm.id NOT IN (SELECT device_model_id FROM published_device_reviews)
                      AND NOT EXISTS (
                          SELECT 1 FROM compatibility_model_statistics AS app
                          WHERE app.canonical_device_model_id = dm.id
                      )
                ) AS ready_to_publish
            ), missing_diagnostic_reviews AS (
                SELECT count(*) AS missing_diagnostics
                FROM map_download_event AS e
                LEFT JOIN map_package AS mp ON mp.id = COALESCE(e.map_package_id, e.reported_map_id)
                LEFT JOIN admin_map_review_task AS review_task
                  ON review_task.event_id = e.event_id
                 AND review_task.task_type = 'MISSING_DIAGNOSTIC'
                WHERE """ + MISSING_DIAGNOSTIC_GAP_WHERE + """
            )
            SELECT
                count(*) FILTER (WHERE is_open_problem) AS installation_issues,
                count(*) FILTER (WHERE is_planned) + (
                    SELECT count(*) FROM map_update_diagnostic
                    WHERE diagnostic_status='ACTIVE' AND is_local_test IS FALSE
                      AND diagnostic_workflow_status = 'PLANNED'
                ) AS planned_fixes,
                count(*) FILTER (WHERE has_github_issue AND NOT is_planned) + (
                    SELECT count(*) FROM map_update_diagnostic
                    WHERE diagnostic_status='ACTIVE' AND is_local_test IS FALSE
                      AND linked_github_issue IS NOT NULL
                      AND diagnostic_workflow_status <> 'PLANNED'
                ) AS github_issues_in_progress,
                count(*) FILTER (WHERE identity_pending) + (
                    -- Counted web installs with no catalog model (Identity review web items).
                    SELECT count(*) FROM web_installer_map_result
                    WHERE canonical_device_model_id IS NULL AND operation = 'install'
                ) AS identity_pending,
                (SELECT ready_to_publish FROM publication_reviews) AS ready_to_publish,
                (SELECT missing_diagnostics FROM missing_diagnostic_reviews)
                    AS missing_diagnostics
            FROM operation_reviews
        """
        with self.connection() as connection:
            # Reads compatibility_model_statistics (publication reviews).
            _skip_jit_compilation(connection)
            row = connection.execute(query).fetchone()
        values = row or {}
        summary = {
            "available": row is not None,
            "installationIssues": int(values["installation_issues"]) if values.get("installation_issues") is not None else None,
            "plannedFixes": int(values["planned_fixes"]) if values.get("planned_fixes") is not None else None,
            "githubIssuesInProgress": int(values["github_issues_in_progress"]) if values.get("github_issues_in_progress") is not None else None,
            "identityPending": int(values["identity_pending"]) if values.get("identity_pending") is not None else None,
            "readyToPublish": int(values["ready_to_publish"]) if values.get("ready_to_publish") is not None else None,
            "missingDiagnostics": int(values["missing_diagnostics"]) if values.get("missing_diagnostics") is not None else None,
        }
        summary["pendingReviewTasks"] = (
            sum(summary[key] for key in (
                "installationIssues", "githubIssuesInProgress",
                "identityPending", "readyToPublish", "missingDiagnostics",
            ))
            if all(summary[key] is not None for key in (
                "installationIssues", "githubIssuesInProgress",
                "identityPending", "readyToPublish", "missingDiagnostics",
            )) else None
        )
        summary["total"] = summary["pendingReviewTasks"]
        return summary

    def identity_pending_counts(self, *, distribution: str | None = None) -> dict[str, int]:
        """Active results per reported identity, and how many await identity review.

        SQL twin of ``admin._identity_is_pending`` over the
        ``compatibility_diagnostic_population`` population, grouped like
        ``admin._diagnostic_summary_by_identity`` (identity, then map result).
        ``distribution`` (``app`` or ``appstore``) limits it to that part of
        the app results.
        """
        clauses = _distribution_clauses({"distribution": distribution}, "compatibility_evidence_event")
        query = """
            WITH results AS (
                SELECT
                    'identity:' || btrim(COALESCE(NULLIF(compatibility_identity, ''), NULLIF(model, ''), 'Unknown')) AS identity_key,
                    bool_and(write_started IS FALSE AND (
                        lower(btrim(COALESCE(failure_stage, ''))) = 'download'
                        OR upper(btrim(COALESCE(failure_code, ''))) = 'INSTALL_BLOCKED_DOWNLOAD_FAILED'
                    )) AS preinstall_download,
                    bool_and(COALESCE(canonical_device_model_id, '') = ''
                             AND upper(btrim(COALESCE(identity_resolution_state, ''))) IN ('', 'UNRESOLVED', 'PENDING')) AS pending
                FROM compatibility_evidence_event
                WHERE diagnostic_status = 'ACTIVE'
                  AND is_local_test IS NOT TRUE
                  AND statistics_exclusion_code IS NULL
                  AND NULLIF(btrim(canonical_device_model_id), '') IS NULL
                  """ + "".join(f"AND {clause} " for clause in clauses) + """
                GROUP BY 1, CASE WHEN operation_id IS NOT NULL AND map_result_index IS NOT NULL
                                 THEN 'result:' || operation_id::text || ':' || map_result_index::text
                                 ELSE COALESCE(operation_id::text, 'legacy:' || event_id::text) END
            )
            SELECT identity_key, count(*) FILTER (WHERE pending AND NOT preinstall_download) AS identity_pending
            FROM results
            GROUP BY identity_key
        """
        with self.connection() as connection:
            return {str(row["identity_key"]): int(row["identity_pending"] or 0)
                    for row in connection.execute(query).fetchall()}

    def installation_problem_counts(
        self, identity_key: str | None = None, *, distribution: str | None = None,
    ) -> dict[str, Any]:
        """Return open installation problems (operations) in total and per identity.

        Uses the exact predicate and unit of the Needs attention installation
        task, so ``total`` equals ``admin_review_summary()['installationIssues']``
        and the per-identity values sum to it. ``identity_key`` limits the
        result to that one identity; ``distribution`` (``app`` or ``appstore``)
        to that part of the app results.
        """
        if distribution is not None and distribution not in APP_DISTRIBUTIONS:
            raise ValueError("invalid app distribution")
        query = """
            WITH """ + INSTALLATION_PROBLEM_OPERATIONS_CTE + """
            SELECT problem_identity_key AS identity_key, count(*) AS problem_count
            FROM operation_reviews
            WHERE is_open_problem
        """ + ("  AND problem_identity_key = %s" if identity_key is not None else "") + (
            "" if distribution is None else "  AND app_store" if distribution == "appstore" else "  AND NOT app_store"
        ) + """
            GROUP BY problem_identity_key
        """
        with self.connection() as connection:
            rows = list(connection.execute(query, (identity_key,) if identity_key is not None else ()).fetchall())
        by_identity = {
            str(row["identity_key"]): int(row["problem_count"] or 0)
            for row in rows if row.get("identity_key")
        }
        return {"total": sum(by_identity.values()), "byIdentity": by_identity}

    def watch_side_failure_counts(self, days: int = 7) -> list[dict[str, Any]]:
        """Watch-side failures and all install results per app release, last ``days``.

        Watch-side failures are not open problems; this read lets the operator
        see a new release that suddenly fails more often at the watch. Unit:
        one map result. Resolved results count too; local and excluded do not.
        """
        days = max(1, min(int(days), 90))
        query = """
            SELECT release_label, max(app_build) AS app_build,
                   count(*) AS results,
                   count(*) FILTER (WHERE phase_outcome = 'FAILED'
                                    AND COALESCE(""" + WATCH_SIDE_FAILURE_SQL + """, FALSE))
                       AS watch_side_failures
            FROM compatibility_evidence_event
            WHERE occurred_at >= now() - make_interval(days => %s)
              AND is_local_test IS NOT TRUE
              AND statistics_exclusion_code IS NULL
              AND NOT (
                  write_started IS FALSE
                  AND (failure_stage = 'download' OR failure_code = 'INSTALL_BLOCKED_DOWNLOAD_FAILED')
              )
            GROUP BY release_label
            ORDER BY watch_side_failures DESC, results DESC, release_label
        """
        with self.connection() as connection:
            return [dict(row) for row in connection.execute(query, (days,)).fetchall()]

    def open_installation_problem_details(self) -> list[dict[str, Any]]:
        """Active result rows of every open installation problem operation.

        The operations are exactly those ``installation_problem_counts``
        counts; each keeps all its active results, as the Admin dialog does.
        """
        return self._reviewed_operation_details("is_open_problem")

    def planned_installation_details(self) -> list[dict[str, Any]]:
        """Active result rows of every operation planned for an app version."""
        return self._reviewed_operation_details("is_planned")

    def _reviewed_operation_details(self, state: str) -> list[dict[str, Any]]:
        query = """
            WITH """ + INSTALLATION_PROBLEM_OPERATIONS_CTE + """
            SELECT operation_key FROM operation_reviews
            WHERE """ + state
        with self.connection() as connection:
            keys = [str(row["operation_key"]) for row in connection.execute(query).fetchall()]
        if not keys:
            return []
        return self._compatibility_operation_details(
            "ACTIVE", None, exclude_statistics=True, operation_keys=keys,
        )

    def missing_diagnostic_failures(self, *, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        """Every active install failure without a matching device report (newest first).

        Same population as the Needs attention ``missingDiagnostics`` count, so
        the list total equals the Dashboard row. Read-only and paginated.
        """
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        with self.connection() as connection:
            rows = list(connection.execute(
                """
                SELECT e.*, p.name AS provider_name, mp.name AS map_package_name,
                       count(*) OVER () AS total_missing_diagnostics
                FROM map_download_event AS e
                LEFT JOIN map_provider AS p ON p.id = e.provider_id
                LEFT JOIN map_package AS mp ON mp.id = COALESCE(e.map_package_id, e.reported_map_id)
                LEFT JOIN admin_map_review_task AS review_task
                  ON review_task.event_id = e.event_id
                 AND review_task.task_type = 'MISSING_DIAGNOSTIC'
                WHERE """ + MISSING_DIAGNOSTIC_GAP_WHERE + """
                ORDER BY e.occurred_at DESC, e.event_id
                LIMIT %s OFFSET %s
                """, (limit, offset),
            ).fetchall())
            total = int(rows[0].get("total_missing_diagnostics") or 0) if rows else None
            if total is None:
                count_row = connection.execute(
                    """
                    SELECT count(*) AS total
                    FROM map_download_event AS e
                    LEFT JOIN map_package AS mp ON mp.id = COALESCE(e.map_package_id, e.reported_map_id)
                    LEFT JOIN admin_map_review_task AS review_task
                      ON review_task.event_id = e.event_id
                     AND review_task.task_type = 'MISSING_DIAGNOSTIC'
                    WHERE """ + MISSING_DIAGNOSTIC_GAP_WHERE,
                ).fetchone()
                total = int((count_row or {}).get("total") or 0)
        return {"rows": [dict(row) for row in rows], "total": total, "limit": limit, "offset": offset}

    def set_missing_diagnostic_review(
        self,
        event_id: str,
        *,
        status: str,
        admin_user_id: int | None,
        note: str | None = None,
        request_id: str | None = None,
    ) -> bool:
        """Dismiss or reopen one map-event review task without touching telemetry."""
        try:
            normalized_event_id = str(UUID(str(event_id).strip()))
        except (ValueError, AttributeError) as exc:
            raise ValueError("invalid_missing_diagnostic_review") from exc
        normalized_status = str(status or "").strip().upper()
        if normalized_status not in {"OPEN", "DISMISSED"}:
            raise ValueError("invalid_missing_diagnostic_review")
        normalized_note = str(note or "").strip() or None
        if normalized_note is not None and len(normalized_note) > 2000:
            raise ValueError("invalid_missing_diagnostic_review")

        with self.connection() as connection:
            event = connection.execute(
                """
                SELECT event_id, provider_id, event_type, outcome
                FROM map_download_event
                WHERE event_id = %s
                FOR UPDATE
                """,
                (normalized_event_id,),
            ).fetchone()
            if not event or event["event_type"] != "INSTALL_FAILED" or event["outcome"] != "FAILED":
                return False
            task = connection.execute(
                """
                SELECT status
                FROM admin_map_review_task
                WHERE event_id = %s AND task_type = 'MISSING_DIAGNOSTIC'
                FOR UPDATE
                """,
                (normalized_event_id,),
            ).fetchone()
            previous_status = str(task["status"] if task else "OPEN")
            if previous_status == normalized_status:
                return True
            if normalized_status == "DISMISSED":
                connection.execute(
                    """
                    INSERT INTO admin_map_review_task (
                        event_id, task_type, status, dismissed_by, dismissed_at,
                        note, updated_at
                    ) VALUES (%s, 'MISSING_DIAGNOSTIC', 'DISMISSED', %s, now(), %s, now())
                    ON CONFLICT (event_id) DO UPDATE SET
                        task_type = EXCLUDED.task_type,
                        status = EXCLUDED.status,
                        dismissed_by = EXCLUDED.dismissed_by,
                        dismissed_at = EXCLUDED.dismissed_at,
                        note = EXCLUDED.note,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (normalized_event_id, admin_user_id, normalized_note),
                )
            else:
                connection.execute(
                    """
                    UPDATE admin_map_review_task
                    SET status = 'OPEN', dismissed_by = NULL, dismissed_at = NULL,
                        note = NULL, updated_at = now()
                    WHERE event_id = %s AND task_type = 'MISSING_DIAGNOSTIC'
                    """,
                    (normalized_event_id,),
                )
            connection.execute(
                """
                INSERT INTO admin_map_review_task_audit (
                    event_id, task_type, previous_status, new_status, note, changed_by
                ) VALUES (%s, 'MISSING_DIAGNOSTIC', %s, %s, %s, %s)
                """,
                (
                    normalized_event_id, previous_status, normalized_status,
                    normalized_note, admin_user_id,
                ),
            )
            self._insert_admin_audit(
                connection,
                admin_user_id=admin_user_id,
                action="map_review.missing_diagnostic_status_changed",
                provider_id=str(event["provider_id"]),
                target=f"map-download-event:{normalized_event_id}",
                request_id=request_id,
                old_status=previous_status,
                new_status=normalized_status,
                reason=normalized_note,
                details={
                    "eventId": normalized_event_id,
                    "taskType": "MISSING_DIAGNOSTIC",
                },
            )
        return True

    @staticmethod
    def _update_not_started_activity(connection, since: datetime, limit: int) -> list[dict[str, Any]]:
        """Retained pre-write update outcomes for Activity only, never KPI evidence."""
        from .update_diagnostics import _update_reason
        rows = list(connection.execute("""
            WITH reports AS (
                SELECT * FROM map_update_diagnostic WHERE is_local_test IS FALSE
            ), agreed AS (
                SELECT operation_id, provider, lower(region) AS region_key
                FROM reports
                GROUP BY operation_id, provider, lower(region)
                HAVING count(DISTINCT (COALESCE(canonical_device_model_id, ''), outcome,
                    COALESCE(payload->>'writeStarted', ''),
                    COALESCE(payload->>'automaticFinishingResult', ''),
                    COALESCE(payload->>'failureCode', ''),COALESCE(payload->>'failureStage', ''))) = 1
                  AND bool_and(outcome='NOT_STARTED' AND payload->>'writeStarted'='false')
            ), latest AS (
                SELECT DISTINCT ON (r.operation_id, r.provider, lower(r.region)) r.*
                FROM reports r JOIN agreed g ON g.operation_id=r.operation_id
                    AND g.provider=r.provider AND g.region_key=lower(r.region)
                ORDER BY r.operation_id, r.provider, lower(r.region), r.occurred_at DESC, r.event_id
            )
            SELECT r.event_id, r.event_id AS diagnostic_report_id, r.operation_id,
                r.occurred_at, r.provider AS provider_id, p.name AS provider_name,
                r.region, 'MAP_UPDATE_NOT_STARTED' AS event_type,
                'UNKNOWN' AS outcome, r.payload, r.canonical_device_model_id,
                m.model, m.variant, m.case_size_mm, m.screen_technology
            FROM latest r LEFT JOIN map_provider p ON p.id=r.provider
            LEFT JOIN device_model m ON m.id=r.canonical_device_model_id
            WHERE r.occurred_at >= %s
              AND NOT EXISTS (
                SELECT 1 FROM map_download_event e
                WHERE e.operation_id=r.operation_id AND e.provider_id=r.provider
                  AND lower(e.region)=lower(r.region) AND e.is_local_test IS NOT TRUE
                  AND e.statistics_exclusion_code IS NULL
                  AND ((e.event_type='MAP_UPDATE_SUCCEEDED' AND e.outcome='SUCCEEDED')
                    OR (e.event_type='MAP_UPDATE_FAILED' AND e.outcome='FAILED'))
              )
            ORDER BY r.occurred_at DESC, r.event_id LIMIT %s
        """, (since, limit)).fetchall())
        result = []
        for row in rows:
            row = dict(row)
            row['reason_summary'] = _update_reason(row)[0]
            row['release_label'] = (row.get('payload') or {}).get('releaseLabel') if isinstance(row.get('payload'), dict) else None
            row.pop('payload', None)
            result.append(row)
        return result

    def admin_overview_map_snapshot(
        self,
        since: datetime,
        *,
        period: str = "24h",
        time_zone: str = "UTC",
        recent_limit: int = 8,
        distribution: str | None = None,
    ) -> dict[str, Any]:
        """Return map-operation aggregates for the authenticated Overview.

        The native map-event stream and compatibility evidence share the same
        random operation ID when both are available. Match provider and region
        within that session before suppressing a compatibility result. Custom
        IMG results count in Overview totals and their own success chart series.
        Map statistics keeps diagnostic-only and custom results visible with
        unknown package and geography; provider + region is never a package
        identity. No records are changed.

        ``distribution`` (``app`` or ``appstore``) limits the totals and the
        trend to that part of the app results, for the Dashboard App and App
        Store views; that snapshot carries no Activity.
        """
        # Dashboard metrics and trends are projections of the same canonical
        # map-statistics read model used by the Maps page. Keep raw map-event
        # queries below for activity/review context only; they must not define
        # a second install population.
        metric_filters: dict[str, Any] = {} if period == "all" else {"dateFrom": since}
        if distribution is not None:
            metric_filters["distribution"] = distribution
        canonical_rows = self.map_statistics(metric_filters)
        period_metrics = _canonical_map_statistics_summary(canonical_rows)
        canonical_event_count = sum(
            int(row.get("event_count") or 0) for row in canonical_rows
        )
        trend_filters = dict(metric_filters)
        if period == "all":
            observed_starts = [
                row.get("first_occurred_at")
                for row in canonical_rows
                if isinstance(row.get("first_occurred_at"), datetime)
            ]
            if observed_starts:
                trend_filters["dateFrom"] = min(observed_starts)
        trend, bucket = self.map_statistics_trend(
            trend_filters, period=period, time_zone=time_zone,
        )

        def snapshot(recent: list[dict[str, Any]]) -> dict[str, Any]:
            trend_rows = [dict(row) for row in trend]
            if trend_rows:
                trend_rows = _fill_overview_trend_buckets(
                    trend_rows,
                    bucket=bucket,
                    since=since,
                    until=datetime.now(timezone.utc),
                    all_time=period == "all",
                    time_zone=time_zone,
                )
            completed = period_metrics["completedInstallCount"]
            failed = period_metrics["failedInstallCount"]
            completed_updates = period_metrics["completedMapUpdateCount"]
            failed_updates = period_metrics["failedMapUpdateCount"]
            completed_downloads = period_metrics["completedDownloadCount"]
            failed_downloads = period_metrics["failedDownloadCount"]
            return {
                "eventCount": canonical_event_count,
                "completedInstallCount": completed,
                "failedInstallCount": failed,
                "installSuccessRate": period_metrics["installSuccessRate"],
                "completedDownloadCount": completed_downloads,
                "failedDownloadCount": failed_downloads,
                "downloadSuccessRate": period_metrics["downloadSuccessRate"],
                "downloadPurposes": period_metrics["downloadPurposes"],
                "completedMapUpdateCount": completed_updates,
                "failedMapUpdateCount": failed_updates,
                "mapUpdateCount": completed_updates + failed_updates,
                "hasData": bool(canonical_rows or recent),
                "recentActivity": [dict(row) for row in recent],
                "trend": trend_rows,
                "bucket": bucket,
            }

        if distribution is not None:
            return snapshot([])

        # Period membership uses the KPI's effective time (receipt time for a
        # client clock far ahead), so Activity and the totals agree.
        event_scope = f"""
            FROM acquisition_activity AS e
            LEFT JOIN map_provider AS p ON p.id = e.provider_id
            LEFT JOIN map_package AS mp ON mp.id = COALESCE(e.map_package_id, e.reported_map_id)
            WHERE {_effective_occurred_at_sql("e")} >= %s
              AND e.is_local_test IS NOT TRUE
              AND e.statistics_exclusion_code IS NULL
              -- Unfinished acquisitions are not shown; dropping them before the
              -- LIMIT keeps them from pushing real activity out.
              AND e.event_type NOT IN ('DOWNLOAD_STARTED', 'DOWNLOAD_PROCESSING')
        """
        compatibility_fallback_cte = """
            WITH classified_fallback AS (
                SELECT
                    e.*,
                    CASE
                        WHEN e.operation_id IS NOT NULL AND e.map_result_index IS NOT NULL
                            THEN e.operation_id::text || ':' || e.map_result_index::text
                        ELSE 'event:' || e.event_id::text
                    END AS result_key,
                    CASE
                        WHEN e.operation_id IS NOT NULL AND e.map_result_index IS NOT NULL
                            THEN e.operation_id::text || ':' || e.map_result_index::text
                        ELSE 'event:' || e.event_id::text
                    END AS operation_key,
                    terento_fresh_result_classification(
                        e.phase_outcome, e.automatic_finishing_result, e.write_started,
                        e.schema_version, e.app_build, e.release_label
                    ) AS result_classification
                FROM compatibility_evidence_event AS e
                WHERE e.is_local_test IS NOT TRUE
                  AND e.statistics_exclusion_code IS NULL
                  -- Only operations with a row that can reach the period
                  -- (effective time is occurred_at or received_at); whole
                  -- operations are kept so results and siblings are unchanged.
                  AND (
                      e.operation_id IN (
                          SELECT recent.operation_id FROM compatibility_evidence_event AS recent
                          WHERE recent.occurred_at >= %s OR recent.received_at >= %s
                      )
                      OR (e.operation_id IS NULL AND (e.occurred_at >= %s OR e.received_at >= %s))
                  )
            ), result_flags AS (
                SELECT
                    result_key,
                    bool_or(result_classification = 'SUCCESS') AS has_success,
                    bool_or(result_classification = 'FAILURE') AS has_failure,
                    count(DISTINCT (result_classification,provider,region,canonical_device_model_id)) > 1 AS has_conflict
                FROM classified_fallback
                GROUP BY result_key
            ), deduplicated_fallback AS (
                SELECT DISTINCT ON (c.result_key)
                    c.*,
                    CASE
                        WHEN f.has_conflict THEN 'UNKNOWN'
                        WHEN f.has_success THEN 'SUCCESS'
                        WHEN f.has_failure THEN 'FAILURE'
                        ELSE c.result_classification
                    END AS result_classification_effective
                FROM classified_fallback AS c
                JOIN result_flags AS f USING (result_key)
                ORDER BY c.result_key, c.occurred_at DESC NULLS LAST, c.event_id DESC
            ), compatibility_fallback AS (
                SELECT
                    e.operation_key,
                    e.operation_id,
                    e.map_result_index,
                    e.canonical_device_model_id,
                    e.compatibility_identity,
                    e.model,
                    e.variant,
                    e.provider AS provider_id,
                    e.region,
                    e.occurred_at,
                    e.release_label,
                    CASE WHEN e.result_classification_effective = 'FAILURE'
                         THEN 'FAILED' ELSE 'SUCCEEDED' END AS outcome
                FROM deduplicated_fallback AS e
                WHERE e.result_classification_effective IN ('SUCCESS', 'FAILURE')
                  AND """ + _effective_occurred_at_sql("e") + """ >= %s
                   -- A final compatibility failure is an installation
                   -- outcome only when writing actually started. False and
                   -- current unknown write facts remain outside installs.
                   AND NOT EXISTS (
                       SELECT 1
                       FROM map_download_event AS installed
                       LEFT JOIN map_package AS installed_package
                         ON installed_package.id = COALESCE(installed.map_package_id, installed.reported_map_id)
                       WHERE installed.operation_id = e.operation_id
                         AND installed.provider_id = e.provider
                         AND (installed.map_result_index=e.map_result_index OR (
                             installed.map_result_index IS NULL AND
                             (SELECT count(*) FROM deduplicated_fallback sibling
                              WHERE sibling.operation_id=e.operation_id AND sibling.provider=e.provider
                                AND sibling.region IS NOT DISTINCT FROM e.region)=1))
                         AND installed.component_kind IS DISTINCT FROM 'contours'
                         AND ((installed.event_type='INSTALL_SUCCEEDED' AND installed.outcome='SUCCEEDED')
                           OR (installed.event_type='INSTALL_FAILED' AND installed.outcome='FAILED'))
                         AND (
                             installed.region IS NOT DISTINCT FROM e.region
                             OR (
                                 installed_package.provider_id = installed.provider_id
                                 AND e.region IN (
                                     installed_package.provider_region_id,
                                     installed_package.canonical_region_id,
                                     installed_package.region
                                 )
                                 AND installed.region IN (
                                     installed_package.provider_region_id,
                                     installed_package.canonical_region_id,
                                     installed_package.region
                                 )
                             )
                         )
                         AND installed.is_local_test IS NOT TRUE
                         AND installed.statistics_exclusion_code IS NULL
                         AND installed.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')
                         AND ((e.result_classification_effective = 'SUCCESS'
                               AND installed.event_type = 'INSTALL_SUCCEEDED')
                              OR (e.result_classification_effective = 'FAILURE'
                                  AND installed.event_type = 'INSTALL_FAILED'))
                   )
            )
        """
        with self.connection() as connection:
            recent = list(connection.execute(
                f"""
                {compatibility_fallback_cte}, acquisition_events AS (
                    SELECT
                        e.*,
                        CASE
                            WHEN e.event_type NOT LIKE 'DOWNLOAD_%%' THEN 'event:' || e.event_id::text
                            WHEN e.acquisition_id IS NOT NULL
                                THEN 'acquisition:' || e.acquisition_id::text || ':'
                                     || COALESCE(e.operation_id::text, '') || ':'
                                     || COALESCE(e.provider_id, '') || ':'
                                     || COALESCE(e.map_package_id::text, '') || ':'
                                     || COALESCE(e.component_kind, '')
                            WHEN e.operation_id IS NOT NULL
                                THEN 'legacy:' || e.operation_id::text || ':'
                                     || COALESCE(e.provider_id, '') || ':'
                                     || COALESCE(e.map_package_id::text, '') || ':'
                                     || COALESCE(e.component_kind, '')
                            ELSE 'event:' || e.event_id::text
                        END AS lifecycle_key
                    FROM map_download_event AS e
                    WHERE e.is_local_test IS NOT TRUE
                      AND e.statistics_exclusion_code IS NULL
                ), recent_lifecycles AS (
                    -- Lifecycles with an event that can reach the period; the
                    -- window below then sorts only those whole lifecycles.
                    SELECT DISTINCT lifecycle_key FROM acquisition_events
                    WHERE occurred_at >= %s OR received_at >= %s
                ), acquisition_activity AS (
                    SELECT DISTINCT ON (e.lifecycle_key)
                        e.*,
                        jsonb_agg(jsonb_build_object('type', e.event_type, 'at', e.occurred_at)) OVER (
                            PARTITION BY e.lifecycle_key
                            ORDER BY e.occurred_at, CASE e.event_type WHEN 'DOWNLOAD_STARTED' THEN 0 WHEN 'DOWNLOAD_PROCESSING' THEN 1 ELSE 2 END, e.event_id
                            ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
                        ) AS lifecycle
                    FROM acquisition_events AS e
                    WHERE e.lifecycle_key IN (SELECT lifecycle_key FROM recent_lifecycles)
                    ORDER BY e.lifecycle_key,
                        CASE WHEN e.event_type IN ('DOWNLOAD_SUCCEEDED', 'DOWNLOAD_FAILED', 'DOWNLOAD_CANCELLED', 'DOWNLOAD_INTERRUPTED') THEN 0 ELSE 1 END,
                        e.occurred_at DESC, e.event_id DESC
                )
                SELECT
                    e.event_id::text AS event_id,
                    e.operation_id::text AS operation_id,
                    e.map_result_index,
                    e.provider_id,
                    p.name AS provider_name,
                    e.map_package_id,
                    COALESCE(mp.name, e.map_package_id, e.reported_map_id) AS map_package_name,
                    COALESCE(mp.name, e.region, e.map_package_id, e.reported_map_id) AS display_name,
                    COALESCE(e.region, mp.region) AS region,
                    mp.country AS region_country,
                    e.event_type,
                    e.outcome,
                    e.app_build,
                    e.release_label,
                    e.occurred_at,
                    e.component_kind,
                    e.lifecycle,
                    e.failure_reason,
                    NULL AS canonical_device_model_id,
                    NULL AS compatibility_identity,
                    NULL AS model,
                    NULL AS variant
                {event_scope}
                UNION ALL
                SELECT
                    NULL::text AS event_id,
                    c.operation_id::text AS operation_id,
                    c.map_result_index,
                    c.provider_id,
                    p.name AS provider_name,
                    NULL AS map_package_id,
                    c.region AS map_package_name,
                    COALESCE(c.region, 'Multiple map regions') AS display_name,
                    c.region AS region,
                    NULL AS region_country,
                    CASE WHEN c.outcome = 'FAILED' THEN 'INSTALL_FAILED'
                         ELSE 'INSTALL_SUCCEEDED' END AS event_type,
                    c.outcome,
                    NULL AS app_build,
                    c.release_label,
                    c.occurred_at,
                    NULL AS component_kind,
                    NULL AS lifecycle,
                    NULL AS failure_reason,
                    c.canonical_device_model_id,
                    c.compatibility_identity,
                    c.model,
                    c.variant
                FROM compatibility_fallback AS c
                LEFT JOIN map_provider AS p ON p.id = c.provider_id
                ORDER BY occurred_at DESC
                LIMIT %s
                """,
                (since, since, since, since, since, since, since, since, recent_limit),
            ).fetchall())
            recent = _enrich_activity_models(connection, recent)
            recent.extend(self._update_not_started_activity(connection, since, recent_limit))
            recent.sort(key=lambda row: (row['occurred_at'], str(row.get('event_id') or '')), reverse=True)
            recent = recent[:recent_limit]
        return snapshot(recent)

    def admin_user_count(self) -> int:
        with self.connection() as connection:
            row = connection.execute("SELECT count(*) AS count FROM admin_user").fetchone()
        return int(row["count"])

    def create_admin_user(self, username: str, password_hash: str) -> dict[str, Any]:
        query = """
            INSERT INTO admin_user (username, password_hash)
            VALUES (%s, %s)
            RETURNING id, username, password_hash, created_at, last_login_at
        """
        with self.connection() as connection:
            return dict(connection.execute(query, (username, password_hash)).fetchone())

    def admin_user_by_username(self, username: str) -> dict[str, Any] | None:
        query = "SELECT id, username, password_hash, created_at, last_login_at FROM admin_user WHERE username = %s"
        with self.connection() as connection:
            row = connection.execute(query, (username,)).fetchone()
        return dict(row) if row else None

    def create_admin_session(
        self, user_id: int, session_hash: str, csrf_hash: str, expires_at: datetime
    ) -> None:
        with self.connection() as connection:
            connection.execute("DELETE FROM admin_session WHERE expires_at <= now()")
            connection.execute(
                "INSERT INTO admin_session (token_hash, admin_user_id, csrf_token_hash, expires_at) VALUES (%s, %s, %s, %s)",
                (session_hash, user_id, csrf_hash, expires_at),
            )
            connection.execute("UPDATE admin_user SET last_login_at = now() WHERE id = %s", (user_id,))

    def admin_session(self, session_hash: str) -> dict[str, Any] | None:
        query = """
            SELECT u.id, u.username, u.password_hash, u.created_at, u.last_login_at,
                   s.csrf_token_hash, s.expires_at
            FROM admin_session s JOIN admin_user u ON u.id = s.admin_user_id
            WHERE s.token_hash = %s AND s.expires_at > now()
        """
        with self.connection() as connection:
            row = connection.execute(query, (session_hash,)).fetchone()
        return dict(row) if row else None

    def delete_admin_session(self, session_hash: str) -> None:
        with self.connection() as connection:
            connection.execute("DELETE FROM admin_session WHERE token_hash = %s", (session_hash,))

    def update_admin_user(
        self, user_id: int, username: str, password_hash: str, *, keep_session_hash: str | None = None,
    ) -> dict[str, Any]:
        """A password change signs out every other session of this user in the same transaction."""
        query = """
            UPDATE admin_user SET username = %s, password_hash = %s, updated_at = now()
            WHERE id = %s
            RETURNING id, username, password_hash, created_at, last_login_at
        """
        with self.connection() as connection:
            previous = connection.execute(
                "SELECT password_hash FROM admin_user WHERE id = %s FOR UPDATE", (user_id,),
            ).fetchone()
            row = connection.execute(query, (username, password_hash, user_id)).fetchone()
            if previous and previous["password_hash"] != password_hash:
                connection.execute(
                    "DELETE FROM admin_session WHERE admin_user_id = %s AND token_hash IS DISTINCT FROM %s",
                    (user_id, keep_session_hash),
                )
        return dict(row)

    def update_device_support_status(
        self,
        device_id: str,
        support_status: str,
        admin_user_id: int | None = None,
        reason: str | None = None,
        note: str | None = None,
    ) -> bool:
        """Update only the operator's support metadata.

        Evidence counts/statuses are computed from compatibility events and are
        intentionally absent from this UPDATE. The value is retained for
        operator review and audit history; installation write authorization is
        derived from active plus map_capable in the policy projection and this
        method is never used as its gate.
        """
        allowed = {"SUPPORTED", "UNSUPPORTED", "NOT_EVALUATED"}
        normalized = support_status.strip().upper()
        if normalized not in allowed:
            raise ValueError("unsupported support decision")
        with self.connection() as connection:
            current = connection.execute(
                "SELECT support_status FROM device_model WHERE id = %s FOR UPDATE",
                (device_id,),
            ).fetchone()
            if current is None:
                return False
            previous = str(current["support_status"])
            if previous != normalized:
                connection.execute(
                    """
                    INSERT INTO device_authorization_audit (
                        device_model_id, previous_status, new_status,
                        reason, note, changed_by
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (device_id, previous, normalized, reason, note, admin_user_id),
                )
                connection.execute(
                    """
                    UPDATE device_model
                    SET support_status = %s, updated_at = now()
                    WHERE id = %s
                    """,
                    (normalized, device_id),
                )
        return True

    def update_public_compatibility_review(
        self,
        device_id: str,
        *,
        action: str,
        admin_user_id: int | None = None,
        note: str | None = None,
    ) -> bool:
        """Publish or withdraw one exact device's evidence projection.

        This operator review changes only the legacy public-review gate. It
        never changes evidence events, calculated status, install counts, or
        device installation authorization.
        """
        normalized_action = action.strip().upper()
        if normalized_action not in {"PUBLISH", "UNPUBLISH"}:
            raise ValueError("unsupported public compatibility review action")
        note = (note or "").strip() or None
        with self.connection() as connection:
            device = connection.execute(
                """
                SELECT id, model, variant
                FROM device_model
                WHERE id = %s AND manufacturer = 'Garmin'
                FOR UPDATE
                """,
                (device_id,),
            ).fetchone()
            if device is None:
                return False
            statistics = connection.execute(
                """
                SELECT compatibility_identity, calculated_status,
                       successful_install_count, recognized_map_capable_evidence
                FROM compatibility_model_statistics
                WHERE canonical_device_model_id = %s
                ORDER BY last_evidence DESC NULLS LAST
                LIMIT 1
                """,
                (device_id,),
            ).fetchone()
            public_display_name = (
                f"{device['model']} · {device['variant']}"
                if device["variant"] else str(device["model"])
            )
            web_successes = int((connection.execute(
                """
                SELECT count(*) AS successes
                FROM web_installer_map_result
                WHERE canonical_device_model_id = %s
                  AND operation = 'install' AND result = 'SUCCEEDED'
                """,
                (device_id,),
            ).fetchone() or {}).get("successes") or 0)
            device_review = connection.execute(
                """
                SELECT model, review_status, public_statistics_enabled, public_display_name
                FROM compatibility_model_review
                WHERE device_model_id = %s
                FOR UPDATE
                """,
                (device_id,),
            ).fetchone()
            if statistics is None:
                # No app identity: the review is keyed by the catalog model and
                # needs counted web installer successes (owner decision 2026-12-05).
                if normalized_action == "PUBLISH" and web_successes == 0:
                    raise ValueError("compatibility evidence is required before publication")
                self._write_device_publication_review(
                    connection, device_id, device_review, normalized_action,
                    public_display_name, note, admin_user_id,
                )
                return True
            compatibility_identity = str(statistics["compatibility_identity"])
            successful_install_count = int(statistics.get("successful_install_count") or 0)
            evidence_status = calculate_compatibility_status(
                successful_install_count=successful_install_count,
                recognized_map_capable_evidence=(
                    statistics.get("recognized_map_capable_evidence") is True
                    or successful_install_count > 0
                ),
            )
            if normalized_action == "PUBLISH" and evidence_status is None and web_successes == 0:
                raise ValueError("recognized map-capable evidence is required before publication")
            if normalized_action == "UNPUBLISH" and device_review is not None:
                # A model published before its first app install is withdrawn as a whole.
                self._write_device_publication_review(
                    connection, device_id, device_review, normalized_action,
                    public_display_name, note, admin_user_id,
                )
            review = connection.execute(
                """
                SELECT model, review_status, public_statistics_enabled, public_display_name
                FROM compatibility_model_review
                WHERE COALESCE(NULLIF(identity_key, ''), model) = %s
                FOR UPDATE
                """,
                (compatibility_identity,),
            ).fetchone()
            review_model_key = compatibility_identity
            if review is None and connection.execute(
                "SELECT 1 FROM compatibility_model_review WHERE model = %s",
                (compatibility_identity,),
            ).fetchone():
                # Legacy rows (migration 013) keep this model key for another identity;
                # readers match identity_key, so the new row only needs a free primary key.
                review_model_key = f"identity:{compatibility_identity}"
            new_review_status = "APPROVED" if normalized_action == "PUBLISH" else "PENDING"
            new_enabled = normalized_action == "PUBLISH"
            previous_status = str(review["review_status"]) if review else None
            previous_enabled = bool(review["public_statistics_enabled"]) if review else None
            changed = (
                review is None
                or previous_status != new_review_status
                or previous_enabled != new_enabled
                or str(review["public_display_name"] or "") != public_display_name
            )
            if review is None:
                connection.execute(
                    """
                    INSERT INTO compatibility_model_review (
                        model, identity_key, review_status,
                        public_statistics_enabled, public_display_name, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, now())
                    """,
                    (
                        review_model_key, compatibility_identity,
                        new_review_status, new_enabled, public_display_name,
                    ),
                )
            elif changed:
                connection.execute(
                    """
                    UPDATE compatibility_model_review
                    SET review_status = %s,
                        public_statistics_enabled = %s,
                        public_display_name = %s,
                        updated_at = now()
                    WHERE model = %s
                    """,
                    (new_review_status, new_enabled, public_display_name, review["model"]),
                )
            if changed:
                connection.execute(
                    """
                    INSERT INTO public_compatibility_review_audit (
                        device_model_id, compatibility_identity,
                        previous_review_status, new_review_status,
                        previous_public_statistics_enabled,
                        new_public_statistics_enabled,
                        public_display_name, note, changed_by
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        device_id, compatibility_identity,
                        previous_status, new_review_status,
                        previous_enabled, new_enabled,
                        public_display_name, note, admin_user_id,
                    ),
                )
        return True

    @staticmethod
    def _write_device_publication_review(
        connection: Any,
        device_id: str,
        review: dict[str, Any] | None,
        action: str,
        public_display_name: str,
        note: str | None,
        admin_user_id: int | None,
    ) -> None:
        """Publish or withdraw a catalog model that has no app identity yet.

        The row is keyed ``device:<id>`` (migration 102); the view never
        matches it. It changes no evidence, count, status or authorization.
        """
        new_review_status = "APPROVED" if action == "PUBLISH" else "PENDING"
        new_enabled = action == "PUBLISH"
        if review is None and not new_enabled:
            return
        previous_status = str(review["review_status"]) if review else None
        previous_enabled = bool(review["public_statistics_enabled"]) if review else None
        if (
            review is not None
            and previous_status == new_review_status
            and previous_enabled == new_enabled
            and str(review["public_display_name"] or "") == public_display_name
        ):
            return
        review_key = f"device:{device_id}"
        if review is None:
            connection.execute(
                """
                INSERT INTO compatibility_model_review (
                    model, device_model_id, review_status,
                    public_statistics_enabled, public_display_name, updated_at
                ) VALUES (%s, %s, %s, %s, %s, now())
                """,
                (review_key, device_id, new_review_status, new_enabled, public_display_name),
            )
        else:
            connection.execute(
                """
                UPDATE compatibility_model_review
                SET review_status = %s,
                    public_statistics_enabled = %s,
                    public_display_name = %s,
                    updated_at = now()
                WHERE model = %s
                """,
                (new_review_status, new_enabled, public_display_name, review["model"]),
            )
        connection.execute(
            """
            INSERT INTO public_compatibility_review_audit (
                device_model_id, compatibility_identity,
                previous_review_status, new_review_status,
                previous_public_statistics_enabled,
                new_public_statistics_enabled,
                public_display_name, note, changed_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                device_id, review_key,
                previous_status, new_review_status,
                previous_enabled, new_enabled,
                public_display_name, note, admin_user_id,
            ),
        )

    def update_model_statistics(self) -> dict[str, dict[str, int]]:
        """Full retained, non-local reported update attempts, never install evidence.

        Replayed UUIDs are idempotent. Distinct report UUIDs for one logical
        operation/map count once only when their identity and result facts agree.
        Conflicting groups remain in history and never inflate attempt totals.
        """
        with self.connection() as connection:
            rows = connection.execute("""
                WITH reports AS (
                    SELECT * FROM map_update_diagnostic WHERE is_local_test IS FALSE
                ), groups AS (
                    SELECT operation_id,provider,lower(region) AS region_key,
                        count(DISTINCT (COALESCE(canonical_device_model_id,''),outcome,
                            COALESCE(payload->>'writeStarted',''),COALESCE(payload->>'automaticFinishingResult',''))) = 1 AS agrees,
                        min(outcome) AS outcome,min(payload->>'writeStarted') AS write_started,
                        min(payload->>'automaticFinishingResult') AS finishing,
                        bool_or(terento_is_app_store_release(payload->>'releaseLabel')) AS app_store
                    FROM reports GROUP BY operation_id,provider,lower(region)
                ), model_groups AS (
                    SELECT DISTINCT r.canonical_device_model_id,g.*
                    FROM reports r JOIN groups g ON g.operation_id=r.operation_id AND g.provider=r.provider AND g.region_key=lower(r.region)
                    WHERE r.canonical_device_model_id IS NOT NULL
                )
                SELECT canonical_device_model_id,
                    count(*) FILTER (WHERE agrees AND outcome='SUCCEEDED' AND write_started='true' AND finishing='VERIFIED') AS successful,
                    count(*) FILTER (WHERE agrees AND outcome='FAILED' AND write_started='true') AS failed,
                    count(*) FILTER (WHERE agrees AND outcome='NOT_STARTED') AS not_started,
                    count(*) FILTER (WHERE NOT agrees) AS ambiguous,
                    count(*) FILTER (WHERE agrees AND app_store AND outcome='SUCCEEDED' AND write_started='true' AND finishing='VERIFIED') AS app_store_successful,
                    count(*) FILTER (WHERE agrees AND app_store AND outcome='FAILED' AND write_started='true') AS app_store_failed,
                    count(*) FILTER (WHERE agrees AND app_store AND outcome='NOT_STARTED') AS app_store_not_started
                FROM model_groups GROUP BY canonical_device_model_id
            """).fetchall()
        # The App Store part is included in the totals (Admin shows it apart).
        return {row['canonical_device_model_id']: {
            'successfulUpdateCount':int(row['successful']), 'failedUpdateCount':int(row['failed']),
            'attemptedUpdateCount':int(row['successful'])+int(row['failed']),
            'notStartedCount':int(row['not_started']), 'ambiguousUpdateCount':int(row['ambiguous']),
            'appStore': {'successfulUpdateCount': int(row['app_store_successful'] or 0),
                         'failedUpdateCount': int(row['app_store_failed'] or 0),
                         'notStartedCount': int(row['app_store_not_started'] or 0)},
        } for row in rows}

    def update_issue_queue_diagnostics(self, *, planned: bool = False) -> list[dict[str, Any]]:
        """Active update reports followed in a GitHub issue, or the planned ones."""
        state = ("d.diagnostic_workflow_status = 'PLANNED'" if planned else
                 "d.linked_github_issue IS NOT NULL AND d.diagnostic_workflow_status <> 'PLANNED'")
        with self.connection() as connection:
            return list(connection.execute("""
                SELECT d.*, 'update' AS source, m.model AS canonical_device_model_name, m.variant AS canonical_device_variant
                FROM map_update_diagnostic d LEFT JOIN device_model m ON m.id=d.canonical_device_model_id
                WHERE d.is_local_test IS FALSE AND d.diagnostic_status='ACTIVE'
                  AND """ + state + """
                ORDER BY d.occurred_at DESC,d.event_id
            """).fetchall())

    def review_update_diagnostic(self, diagnostic_id: str, *, action: str,
                                 admin_user_id: int | None, linked_github_issue: str | None = None,
                                 planned_version: str | None = None, resolution_reason: str | None = None,
                                 resolution_note: str | None = None,
                                 reopen_only_note_prefix: str | None = None) -> bool:
        """Change exactly one report's review state; evidence remains immutable.

        ``plan`` puts a failed report on the list of ``planned_version`` with a
        required note; without a version it takes the report off that list.

        With ``reopen_only_note_prefix`` a reopen is refused (``PermissionError``)
        unless the resolution has no Admin user and its note starts with that
        prefix: the operator agent may undo only its own resolution.
        """
        identifier = str(UUID(diagnostic_id))
        if action not in {'issue','plan','resolve','reopen'}:
            raise ValueError('invalid_update_action')
        issue = (linked_github_issue or '').strip() or None
        if issue and not re.fullmatch(r'#[1-9][0-9]{0,9}', issue):
            raise ValueError('invalid_github_issue')
        note = (resolution_note or '').strip() or None
        if note and len(note) > 2000:
            raise ValueError('resolution_note_too_long')
        if action == 'resolve' and resolution_reason not in RESOLUTION_REASONS:
            raise ValueError('resolution_reason_required')
        if action == 'plan':
            planned_version, note = plan_target(planned_version, note)
        with self.connection() as connection:
            row = connection.execute("""SELECT event_id,diagnostic_status,diagnostic_workflow_status,
                linked_github_issue,resolution_code,resolution_note,planned_version,planned_note,
                resolved_at,resolved_by,outcome
                FROM map_update_diagnostic WHERE event_id=%s AND is_local_test IS FALSE FOR UPDATE""", (identifier,)).fetchone()
            if not row:
                return False
            # Like the install lifecycle, a row already in the target status is a no-op:
            # never rewrite its workflow, resolution facts or resolver.
            if (action, row['diagnostic_status']) in {('reopen','ACTIVE'),('resolve','RESOLVED')}:
                return True
            if action == 'reopen' and reopen_only_note_prefix is not None and (
                row.get('resolved_by') is not None
                or not str(row.get('resolution_note') or '').startswith(reopen_only_note_prefix)
            ):
                raise PermissionError('not_agent_resolution')
            previous = {key:row.get(key) for key in ('diagnostic_status','diagnostic_workflow_status','linked_github_issue',
                                                     'resolution_code','resolution_note','planned_version','planned_note')}
            next_state = dict(previous)
            if action == 'issue':
                next_state['linked_github_issue'] = issue
                if row['diagnostic_status'] == 'ACTIVE' and row['diagnostic_workflow_status'] != 'PLANNED':
                    next_state['diagnostic_workflow_status'] = 'IN_PROGRESS' if issue else 'OPEN'
            elif action == 'plan':
                if row['diagnostic_status'] != 'ACTIVE' or row['outcome'] != 'FAILED':
                    raise ValueError('only_an_active_failure_can_be_planned')
                next_state.update(
                    diagnostic_workflow_status='PLANNED' if planned_version else
                    'IN_PROGRESS' if row.get('linked_github_issue') else 'OPEN',
                    planned_version=planned_version,planned_note=note)
            elif action == 'resolve':
                next_state.update(diagnostic_status='RESOLVED',diagnostic_workflow_status='OPEN',
                                  resolution_code=resolution_reason,resolution_note=note,
                                  planned_version=None,planned_note=None)
            else:
                next_state.update(diagnostic_status='ACTIVE',diagnostic_workflow_status='IN_PROGRESS' if row.get('linked_github_issue') else 'OPEN',
                                  resolution_code=None,resolution_note=None)
            if next_state == previous:
                return True
            connection.execute("""UPDATE map_update_diagnostic SET diagnostic_status=%s,diagnostic_workflow_status=%s,
                linked_github_issue=%s,resolution_code=%s,resolution_note=%s,planned_version=%s,planned_note=%s,
                resolved_at=CASE WHEN %s='RESOLVED' THEN COALESCE(resolved_at,now()) ELSE NULL END,
                resolved_by=CASE WHEN %s='RESOLVED' THEN %s::bigint ELSE NULL END
                WHERE event_id=%s""", (next_state['diagnostic_status'],next_state['diagnostic_workflow_status'],
                next_state['linked_github_issue'],next_state['resolution_code'],next_state['resolution_note'],
                next_state['planned_version'],next_state['planned_note'],
                next_state['diagnostic_status'],next_state['diagnostic_status'],
                admin_user_id if action == 'resolve' else row.get('resolved_by'),identifier))
            connection.execute("""INSERT INTO map_update_diagnostic_audit(event_id,action,previous_state,next_state,changed_by)
                VALUES(%s,%s,%s::jsonb,%s::jsonb,%s)""", (identifier,action,json.dumps(previous),json.dumps(next_state),admin_user_id))
            details = {'previous':previous,'next':next_state}
            if action == 'reopen' and note:
                # A reopen clears the resolution note on the row; the reason stays in the audit.
                details['note'] = note
            self._insert_admin_audit(connection,admin_user_id=admin_user_id,action='update_diagnostic.'+action,
                                     target=identifier,details=details)
            return True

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
        """Resolve or reopen all map-result rows belonging to one install.

        Evidence rows are never deleted. Lifecycle fields and the audit trail
        are admin-only workflow metadata and cannot authorize device writes.
        With ``reopen_only_note_prefix`` a reopen is refused (``PermissionError``,
        nothing changed) when any resolved row has an Admin user or a note
        without that prefix: the operator agent may undo only its own resolution.
        """
        allowed_statuses = {"ACTIVE", "RESOLVED"}
        status = new_status.strip().upper()
        if status not in allowed_statuses:
            raise ValueError("unsupported diagnostic status")
        if status == "RESOLVED" and resolution_reason not in RESOLUTION_REASONS:
            raise ValueError("a resolution reason is required")
        operation_key = operation_key.strip()
        if not operation_key or len(operation_key) > 160:
            raise ValueError("invalid diagnostic record")
        linked_issue = (linked_github_issue or "").strip() or None
        if linked_issue:
            issue_match = re.fullmatch(r"#?([1-9]\d{0,9})", linked_issue)
            if not issue_match:
                raise ValueError("invalid GitHub issue reference")
            linked_issue = f"#{int(issue_match.group(1))}"
        note = (resolution_note or "").strip() or None
        scope_sql, scope_parameters = self._diagnostic_scope(operation_key)
        with self.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT event_id, diagnostic_status, diagnostic_workflow_status,
                       linked_github_issue, resolved_by, resolution_note
                FROM compatibility_evidence_event
                WHERE {scope_sql}
                ORDER BY event_id
                FOR UPDATE
                """,
                scope_parameters,
            ).fetchall()
            if status == "ACTIVE" and reopen_only_note_prefix is not None and any(
                str(row["diagnostic_status"]) == "RESOLVED"
                and (
                    row.get("resolved_by") is not None
                    or not str(row.get("resolution_note") or "").startswith(reopen_only_note_prefix)
                )
                for row in rows
            ):
                raise PermissionError("not_agent_resolution")
            for row in rows:
                previous = str(row["diagnostic_status"])
                if previous == status:
                    continue
                previous_workflow = str(row.get("diagnostic_workflow_status") or "OPEN")
                existing_issue = str(row.get("linked_github_issue") or "").strip() or None
                next_workflow = (
                    "IN_PROGRESS"
                    if status == "ACTIVE" and (linked_issue or existing_issue)
                    else "OPEN"
                    if status == "ACTIVE"
                    else "OPEN"
                )
                if status == "RESOLVED":
                    connection.execute(
                        """
                        UPDATE compatibility_evidence_event
                        SET diagnostic_status = 'RESOLVED',
                            resolution_code = %s,
                            resolution_reason = %s,
                            resolution_note = %s,
                            linked_github_issue = COALESCE(%s, linked_github_issue),
                            diagnostic_workflow_status = %s,
                            planned_version = NULL,
                            planned_note = NULL,
                            resolved_at = now(),
                            resolved_by = %s
                        WHERE event_id = %s
                        """,
                        (resolution_reason, resolution_reason, note, linked_issue,
                         next_workflow, admin_user_id, row["event_id"]),
                    )
                else:
                    connection.execute(
                        """
                        UPDATE compatibility_evidence_event
                        SET diagnostic_status = 'ACTIVE',
                            diagnostic_workflow_status = %s,
                            resolved_at = NULL,
                            resolved_by = NULL
                        WHERE event_id = %s
                        """,
                        (next_workflow, row["event_id"]),
                    )
                connection.execute(
                    """
                    INSERT INTO compatibility_diagnostic_lifecycle_audit (
                        event_id, previous_status, new_status,
                        resolution_reason, resolution_note,
                        linked_github_issue, changed_by,
                        previous_workflow_status, new_workflow_status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (row["event_id"], previous, status,
                     resolution_reason, note, linked_issue, admin_user_id,
                     previous_workflow, next_workflow),
                )
            return len(rows)

    def update_diagnostic_issue(
        self,
        operation_key: str,
        *,
        linked_github_issue: str | None,
        admin_user_id: int | None = None,
    ) -> int:
        """Link or unlink a GitHub issue without changing evidence semantics."""
        operation_key = operation_key.strip()
        if not operation_key or len(operation_key) > 160:
            raise ValueError("invalid diagnostic record")
        raw_issue = (linked_github_issue or "").strip()
        if raw_issue:
            match = re.fullmatch(r"#?([1-9]\d{0,9})", raw_issue)
            if not match:
                raise ValueError("invalid GitHub issue reference")
            linked_github_issue = f"#{int(match.group(1))}"
        else:
            linked_github_issue = None
        scope_sql, scope_parameters = self._diagnostic_scope(operation_key)
        with self.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT event_id, diagnostic_status, diagnostic_workflow_status,
                       linked_github_issue
                FROM compatibility_evidence_event
                WHERE {scope_sql}
                ORDER BY event_id
                FOR UPDATE
                """,
                scope_parameters,
            ).fetchall()
            for row in rows:
                previous_workflow = str(row.get("diagnostic_workflow_status") or "OPEN")
                current_issue = str(row.get("linked_github_issue") or "").strip() or None
                next_workflow = (
                    "PLANNED"
                    if previous_workflow == "PLANNED"
                    else "IN_PROGRESS"
                    if linked_github_issue and str(row.get("diagnostic_status")) == "ACTIVE"
                    else "OPEN"
                    if not linked_github_issue and previous_workflow in {"IN_PROGRESS", "UNDER_REVIEW"}
                    else previous_workflow
                )
                if current_issue == linked_github_issue and previous_workflow == next_workflow:
                    continue
                connection.execute(
                    """
                    UPDATE compatibility_evidence_event
                    SET linked_github_issue = %s,
                        diagnostic_workflow_status = %s
                    WHERE event_id = %s
                    """,
                    (linked_github_issue, next_workflow, row["event_id"]),
                )
                connection.execute(
                    """
                    INSERT INTO compatibility_diagnostic_lifecycle_audit (
                        event_id, previous_status, new_status,
                        linked_github_issue, changed_by,
                        previous_workflow_status, new_workflow_status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (row["event_id"], row.get("diagnostic_status") or "ACTIVE",
                     row.get("diagnostic_status") or "ACTIVE", linked_github_issue,
                     admin_user_id, previous_workflow, next_workflow),
                )
            return len(rows)

    def plan_diagnostic(
        self,
        operation_key: str,
        *,
        planned_version: str | None,
        note: str | None = None,
        admin_user_id: int | None = None,
    ) -> int:
        """Plan the fix of active failed results for one app version, or undo it.

        Only failed results in the exact scope change; without a version they
        return to the review queue. Evidence and statistics stay unchanged.
        Returns 0 when the scope has no active failed result.
        """
        planned_version, note = plan_target(planned_version, note)
        operation_key = operation_key.strip()
        if not operation_key or len(operation_key) > 160:
            raise ValueError("invalid diagnostic record")
        scope_sql, scope_parameters = self._diagnostic_scope(operation_key)
        with self.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT event_id, diagnostic_workflow_status, linked_github_issue,
                       planned_version, planned_note
                FROM compatibility_evidence_event
                WHERE {scope_sql}
                  AND diagnostic_status = 'ACTIVE' AND phase_outcome = 'FAILED'
                ORDER BY event_id
                FOR UPDATE
                """,
                scope_parameters,
            ).fetchall()
            for row in rows:
                issue = str(row.get("linked_github_issue") or "").strip() or None
                previous = str(row.get("diagnostic_workflow_status") or "OPEN")
                status = "PLANNED" if planned_version else "IN_PROGRESS" if issue else "OPEN"
                if (previous, row.get("planned_version"), row.get("planned_note")) == (status, planned_version, note):
                    continue
                connection.execute(
                    """
                    UPDATE compatibility_evidence_event
                    SET diagnostic_workflow_status = %s, planned_version = %s, planned_note = %s
                    WHERE event_id = %s
                    """,
                    (status, planned_version, note, row["event_id"]),
                )
                connection.execute(
                    """
                    INSERT INTO compatibility_diagnostic_lifecycle_audit (
                        event_id, previous_status, new_status, resolution_note,
                        linked_github_issue, changed_by,
                        previous_workflow_status, new_workflow_status, planned_version
                    ) VALUES (%s, 'ACTIVE', 'ACTIVE', %s, %s, %s, %s, %s, %s)
                    """,
                    (row["event_id"], note, issue, admin_user_id, previous, status, planned_version),
                )
            return len(rows)

    @staticmethod
    def enrich_device_specifications(connection, device_id: str, specifications: dict, source: str, version: str, skus=(),
                                     evidence_fields: dict | None = None) -> None:
        # map_capable is recorded as evidence only: its column is written by the
        # catalog upsert (new rows / Unknown rows) and never overwritten here.
        values = {k: v for k, v in specifications.items()
                  if k in {"screen_technology", "solar", "inreach", "map_capable"} and v is not None}
        if values:
            checked = datetime.now(timezone.utc).isoformat()
            evidence = {key: {"value": value, "source": source, "version": version, "checkedAt": checked} for key, value in values.items()}
            for key, field in (evidence_fields or {}).items():
                if key in evidence and field:
                    evidence[key]["field"] = field
            connection.execute("""UPDATE device_model SET screen_technology=COALESCE(%s,screen_technology),
                solar=COALESCE(%s,solar), inreach=COALESCE(%s,inreach), specification_source=%s,
                specification_checked_at=now(), specification_evidence=specification_evidence || %s::jsonb,
                updated_at=now() WHERE id=%s""",
                (values.get("screen_technology"), values.get("solar"), values.get("inreach"), source, json.dumps(evidence), device_id))
        # A changed product page (new version) adds no second link for an SKU
        # the model already has; the first link keeps its review decision.
        # Link writers take one lock so two runs cannot both pass NOT EXISTS.
        if skus:
            connection.execute("SELECT pg_advisory_xact_lock(hashtext('device_identity_mapping'))")
        for sku in skus:
            connection.execute("""INSERT INTO device_identity_mapping (kind,value,device_model_id,source_url,source_version)
                SELECT 'RETAIL_SKU',%s,%s,%s,%s WHERE NOT EXISTS (SELECT 1 FROM device_identity_mapping m
                WHERE m.kind='RETAIL_SKU' AND m.value=%s AND m.device_model_id=%s)""", (sku, device_id, source, version, sku, device_id))

    def identity_assignment_audit(self) -> dict:
        from .identity_registry import build_assignment_audit
        with self.connection() as connection:
            events = list(connection.execute("SELECT * FROM compatibility_evidence_event WHERE is_local_test IS NOT TRUE ORDER BY occurred_at,event_id").fetchall())
            devices = list(connection.execute("SELECT * FROM device_model").fetchall())
            mappings = list(connection.execute("SELECT * FROM device_identity_mapping").fetchall())
            corrections = list(connection.execute("SELECT * FROM device_identity_source_correction ORDER BY id").fetchall())
            return build_assignment_audit(events, devices, mappings, corrections)

    def identity_assignment_conflicts(self) -> list[dict[str, Any]]:
        """Assigned results whose catalog model the current catalog contradicts.

        App results (active, nonlocal, counted) and counted web results with a
        catalog model, checked with the same rule as a new assignment
        (``selected_identity_conflicts``): a reviewed Garmin code link names a
        different model (``hard``), or a reported fact contradicts the model
        and no manual assignment with a written reason confirmed it. Read
        only; it never changes an assignment. Newest first.
        """
        with self.connection() as connection:
            app_rows = list(connection.execute(
                """
                SELECT e.*, COALESCE(e.operation_id::text, 'legacy:' || e.event_id::text) AS operation_key,
                       latest.action AS latest_action,
                       latest.new_canonical_device_model_id AS latest_device_id,
                       latest.assessment -> 'decision' ->> 'decisionType' AS latest_decision,
                       NULLIF(btrim(COALESCE(latest.note, '')), '') AS latest_note
                FROM compatibility_evidence_event AS e
                LEFT JOIN LATERAL (
                    SELECT a.action, a.new_canonical_device_model_id, a.assessment, a.note
                    FROM compatibility_identity_resolution_audit AS a
                    WHERE a.event_id = e.event_id
                    ORDER BY a.id DESC LIMIT 1
                ) AS latest ON TRUE
                WHERE e.diagnostic_status = 'ACTIVE'
                  AND e.is_local_test IS NOT TRUE
                  AND e.statistics_exclusion_code IS NULL
                  AND NULLIF(btrim(e.canonical_device_model_id), '') IS NOT NULL
                ORDER BY e.occurred_at DESC, e.event_id
                """
            ).fetchall())
            web_rows = list(connection.execute(
                """
                SELECT e.event_id, e.occurred_at, e.model, e.usb_vendor_id, e.usb_product_id,
                       e.canonical_device_model_id, latest.action AS latest_action,
                       latest.new_canonical_device_model_id AS latest_device_id,
                       NULLIF(btrim(COALESCE(latest.note, '')), '') AS latest_note
                FROM web_installer_map_result AS w
                JOIN web_installer_event AS e USING (event_id)
                LEFT JOIN LATERAL (
                    SELECT a.action, a.new_canonical_device_model_id, a.note
                    FROM web_installer_identity_audit AS a
                    WHERE a.event_id = e.event_id
                    ORDER BY a.id DESC LIMIT 1
                ) AS latest ON TRUE
                WHERE e.canonical_device_model_id IS NOT NULL
                ORDER BY e.occurred_at DESC, e.event_id
                """
            ).fetchall())
            if not app_rows and not web_rows:
                return []
            devices = {str(row["id"]): row for row in connection.execute(
                "SELECT id, model, variant, case_size_mm, screen_technology, solar, inreach FROM device_model").fetchall()}
            mappings = list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall())
            corrections: dict[Any, list[dict[str, Any]]] = {}
            for correction in connection.execute(
                    "SELECT * FROM device_identity_source_correction ORDER BY id").fetchall():
                corrections.setdefault(correction["event_id"], []).append(correction)
        findings: list[dict[str, Any]] = []

        def add(source: str, row: dict[str, Any], event: dict[str, Any], key: str, confirmed: bool) -> None:
            device_id = str(row.get("canonical_device_model_id") or "").strip()
            device = devices.get(device_id)
            if device is None:
                return
            # A code link whose review is still incomplete (another target
            # PENDING) is no fact yet, so it is not counted; it only asks for
            # a confirmed manual decision when an assignment is made.
            conflicts = [conflict for conflict in selected_identity_conflicts(event, device, mappings)
                         if "hard" not in conflict or conflict["hard"]]
            hard = hard_identity_conflicts(conflicts)
            if not hard and (not conflicts or confirmed):
                return
            findings.append({
                "source": source,
                "operationKey": key,
                "eventId": str(row.get("event_id")),
                "occurredAt": row.get("occurred_at"),
                "canonicalDeviceModelId": device_id,
                "reported": str(event.get("rawMTPModel") or event.get("garminModelDescription")
                                or event.get("model") or "").strip() or None,
                "hard": bool(hard),
                "fields": sorted({str(conflict.get("field")) for conflict in (hard or conflicts)}),
            })

        for row in app_rows:
            event = apply_corrections(self._identity_event(row), corrections.get(row["event_id"], []))
            current = str(row.get("canonical_device_model_id") or "").strip()
            # Soft facts stay confirmed by a manual assignment with a written
            # reason to this same model; a reviewed code link never does.
            confirmed = (row.get("latest_decision") == "MANUAL_ASSIGNMENT"
                         and row.get("latest_device_id") == current and bool(row.get("latest_note")))
            key = (f"result:{row['operation_id']}:{row['map_result_index']}"
                   if row.get("operation_id") is not None and row.get("map_result_index") is not None
                   else str(row["operation_key"]))
            add("app", row, event, key, confirmed)
        for row in web_rows:
            current = str(row.get("canonical_device_model_id") or "").strip()
            confirmed = (row.get("latest_action") == "MANUAL_ASSIGN"
                         and row.get("latest_device_id") == current and bool(row.get("latest_note")))
            add("web", row, web_installer_identity_event(row), f"web:{row['event_id']}", confirmed)
        findings.sort(key=lambda item: str(item.get("occurredAt") or ""), reverse=True)
        return findings

    def review_identity_mapping(self, mapping_id: int, status: str, reason: str, admin_user_id: int | None,
                                *, only_note_prefix: str | None = None) -> bool:
        """Approve or reject one code link. With `only_note_prefix` (the operator
        agent) a decision someone else made is refused, never overwritten."""
        if status not in {"APPROVED", "REJECTED"} or not reason.strip() or len(reason) > 1000:
            raise ValueError("a mapping review requires status and evidence reason")
        with self.connection() as connection:
            row = connection.execute("SELECT * FROM device_identity_mapping WHERE id=%s FOR UPDATE", (mapping_id,)).fetchone()
            if row is None:
                return False
            if only_note_prefix is not None and row["status"] != "PENDING" and (
                row["reviewed_by"] is not None or not str(row["review_reason"] or "").startswith(only_note_prefix)
            ):
                raise PermissionError("not_agent_decision")
            if status == "APPROVED" and row["status"] != "APPROVED":
                self._refuse_mapping_against_reports(connection, row)
            connection.execute("INSERT INTO device_identity_mapping_audit (mapping_id,previous_status,new_status,reason,reviewed_by) VALUES (%s,%s,%s,%s,%s)",
                               (mapping_id, row["status"], status, reason, admin_user_id))
            connection.execute("UPDATE device_identity_mapping SET status=%s, review_reason=%s, reviewed_by=%s, reviewed_at=now() WHERE id=%s",
                               (status, reason, admin_user_id, mapping_id))
            return True

    def _refuse_mapping_against_reports(self, connection: Any, mapping: dict[str, Any]) -> None:
        """Refuse to approve a code link that real results contradict (D).

        A result that reports this code but a name, size, screen, Solar or
        inReach fact the target model contradicts, while no other model linked
        to the same code (approved or pending) fits it, would become a hard
        code conflict once the link is approved (libmtp 091e:5359 named every
        fēnix 9 Pro size). Such a link needs the right variant first.
        """
        kind, value = str(mapping["kind"]), str(mapping["value"])
        device = connection.execute(
            "SELECT id, model, variant, case_size_mm, screen_technology, solar, inreach FROM device_model WHERE id=%s",
            (mapping["device_model_id"],)).fetchone()
        if device is None:
            return
        app_events: list[dict[str, Any]] = []
        web_events: list[dict[str, Any]] = []
        usb = re.fullmatch(r"([0-9a-f]{4}):([0-9a-f]{4})", value.lower()) if kind == "USB" else None
        if kind == "USB" and usb:
            vendor, product = int(usb.group(1), 16), int(usb.group(2), 16)
            app_events = list(connection.execute(
                "SELECT * FROM compatibility_evidence_event WHERE is_local_test IS NOT TRUE "
                "AND usb_vendor_id=%s AND usb_product_id=%s", (vendor, product)).fetchall())
            web_events = list(connection.execute(
                "SELECT event_id, model, usb_vendor_id, usb_product_id FROM web_installer_event "
                "WHERE is_test IS NOT TRUE AND usb_vendor_id=%s AND usb_product_id=%s AND model IS NOT NULL",
                (vendor, product)).fetchall())
        elif kind in {"XML_PART_NUMBER", "RETAIL_SKU"}:
            app_events = list(connection.execute(
                "SELECT * FROM compatibility_evidence_event WHERE is_local_test IS NOT TRUE "
                "AND garmin_model_part_number=%s", (value,)).fetchall())
        if not app_events and not web_events:
            return
        alternatives = [
            row for row in connection.execute(
                "SELECT d.id, d.model, d.variant, d.case_size_mm, d.screen_technology, d.solar, d.inreach "
                "FROM device_identity_mapping m JOIN device_model d ON d.id = m.device_model_id "
                "WHERE m.kind=%s AND m.value=%s AND m.status IN ('APPROVED', 'PENDING') AND m.id <> %s",
                (kind, value, mapping["id"])).fetchall()
        ]
        corrections: dict[Any, list[dict[str, Any]]] = {}
        if app_events:
            for correction in connection.execute(
                    "SELECT * FROM device_identity_source_correction WHERE event_id = ANY(%s) ORDER BY id",
                    ([row["event_id"] for row in app_events],)).fetchall():
                corrections.setdefault(correction["event_id"], []).append(correction)
        contradicting: list[dict[str, Any]] = []
        for row, event in [
            *((row, apply_corrections(self._identity_event(row), corrections.get(row["event_id"], [])))
              for row in app_events),
            *((row, web_installer_identity_event(row)) for row in web_events),
        ]:
            conflicts = selected_identity_conflicts(event, device)
            if conflicts and all(selected_identity_conflicts(event, other) for other in alternatives):
                contradicting.append({
                    "eventId": str(row["event_id"]),
                    "reported": str(event.get("rawMTPModel") or event.get("garminModelDescription")
                                    or event.get("model") or "")[:200] or None,
                    "fields": sorted({str(conflict["field"]) for conflict in conflicts}),
                })
        if contradicting:
            raise IdentityResolutionError(
                "identity_mapping_report_conflict",
                "Results with this code report a different model or variant.",
                details={"total": len(contradicting), "examples": contradicting[:5]},
            )

    def correct_identity_source(self, event_id: str, field: str, value: Any, reason: str, admin_user_id: int) -> bool:
        validate_correction(field, value)
        if not reason.strip() or len(reason) > 1000:
            raise ValueError("source correction requires an evidence reason")
        with self.connection() as connection:
            row = connection.execute("SELECT * FROM compatibility_evidence_event WHERE event_id=%s FOR UPDATE", (event_id,)).fetchone()
            if row is None:
                return False
            corrections = list(connection.execute("SELECT * FROM device_identity_source_correction WHERE event_id=%s ORDER BY id", (event_id,)).fetchall())
            effective = apply_corrections(self._identity_event(row), corrections)
            connection.execute("""INSERT INTO device_identity_source_correction
                (event_id,field,previous_value,corrected_value,reason,corrected_by)
                VALUES (%s,%s,%s::jsonb,%s::jsonb,%s,%s)""",
                (event_id, field, json.dumps(effective.get(field)), json.dumps(value), reason.strip(), admin_user_id))
            # No reassignment or change to original metadata/public status.
            return True

    @staticmethod
    def _identity_event(row: dict[str, Any]) -> dict[str, Any]:
        fields = {"rawMTPModel": "raw_mtp_model", "garminModelDescription": "garmin_model_description",
                  "garminModelPartNumber": "garmin_model_part_number", "caseSizeMm": "case_size_mm",
                  "displayType": "display_type", "usbVendorID": "usb_vendor_id", "usbProductID": "usb_product_id",
                  "model": "model", "variant": "variant"}
        return {key: row.get(column) for key, column in fields.items()}

    @staticmethod
    def _diagnostic_scope(operation_key: str) -> tuple[str, tuple[Any, ...]]:
        """Return a strict SQL scope for one result or an explicit batch.

        ``result:<operation UUID>:<index>`` is the canonical per-result key.
        It may only select that exact result, including index zero.  A raw
        operation UUID remains an explicit batch scope for the existing
        operation-level actions.  Legacy ``legacy:<event UUID>`` keys match
        their exact legacy row and never fall back to a wider operation.
        """
        key = operation_key.strip()
        if not key or len(key) > 160:
            raise IdentityResolutionError("invalid_diagnostic_record", "The diagnostic result identifier is invalid.")
        if key.startswith("result:"):
            match = re.fullmatch(r"result:([0-9a-fA-F-]{36}):(0|[1-9][0-9]*)", key)
            if not match:
                raise IdentityResolutionError("invalid_diagnostic_record", "The diagnostic result identifier is invalid.")
            try:
                operation_id = str(UUID(match.group(1)))
            except ValueError as exc:
                raise IdentityResolutionError("invalid_diagnostic_record", "The diagnostic result identifier is invalid.") from exc
            return (
                "operation_id = %s::uuid AND map_result_index = %s",
                (operation_id, int(match.group(2))),
            )

        # Typed comparisons keep the operation/event indexes usable. Only the
        # canonical UUID text matched the former ``::text`` comparison.
        def canonical_uuid(value: str) -> str | None:
            try:
                return value if str(UUID(value)) == value else None
            except ValueError:
                return None

        if key.startswith("legacy:"):
            event_id = canonical_uuid(key.removeprefix("legacy:"))
            if event_id:
                return "operation_id IS NULL AND event_id = %s::uuid", (event_id,)
        elif canonical_uuid(key):
            return "operation_id = %s::uuid", (key,)
        return "FALSE", ()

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
        """Apply an explicit identity review without changing outcomes."""
        allowed_actions = {"ASSIGN", "MANUAL_ASSIGN", "LEAVE_UNRESOLVED", "NOT_IDENTIFIABLE"}
        normalized_action = action.strip().upper()
        if normalized_action not in allowed_actions:
            raise IdentityResolutionError("unsupported_identity_action", "This identity action is not available.")
        if normalized_action in {"ASSIGN", "MANUAL_ASSIGN"}:
            canonical_device_model_id = (canonical_device_model_id or "").strip()
            if not canonical_device_model_id:
                raise IdentityResolutionError("missing_model_selection", "Choose a specific catalog model before confirming.")
        else:
            canonical_device_model_id = None
        reason = (reason or "").strip() or None
        note = (note or "").strip() or None
        operation_key = operation_key.strip()
        scope_sql, scope_parameters = self._diagnostic_scope(operation_key)
        with self.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT *
                FROM compatibility_evidence_event
                WHERE {scope_sql}
                ORDER BY event_id
                FOR UPDATE
                """,
                scope_parameters,
            ).fetchall()
            if not rows:
                return 0
            if canonical_device_model_id is not None:
                device = connection.execute(
                    """
                    SELECT id, model, variant, case_size_mm,
                           screen_technology, solar, inreach
                    FROM device_model
                    WHERE id = %s AND manufacturer = 'Garmin'
                    """,
                    (canonical_device_model_id,),
                ).fetchone()
                if device is None:
                    raise IdentityResolutionError("canonical_device_not_found", "That catalog model is no longer available.")
                new_identity = f"{device['model']} · {device['variant']}" if device["variant"] else str(device["model"])
            else:
                new_identity = "Identity unresolved" if normalized_action == "LEAVE_UNRESOLVED" else "Identity not identifiable"
            reviewed_assessments: dict[Any, tuple[str, dict[str, Any], str | None]] = {}
            if normalized_action in {"ASSIGN", "MANUAL_ASSIGN"}:
                devices = list(connection.execute("SELECT * FROM device_model").fetchall())
                mappings = list(connection.execute("SELECT * FROM device_identity_mapping").fetchall())
                conflict_details: list[dict[str, Any]] = []
                code_conflict_details: list[dict[str, Any]] = []
                for row in rows:
                    corrections = list(connection.execute("SELECT * FROM device_identity_source_correction WHERE event_id=%s ORDER BY id", (row["event_id"],)).fetchall())
                    event = apply_corrections(self._identity_event(row), corrections)
                    assessment = assess_identity(event, devices, mappings)
                    conflicts = selected_identity_conflicts(event, device, mappings)
                    hard_conflicts = hard_identity_conflicts(conflicts)
                    if hard_conflicts:
                        code_conflict_details.extend(self._identity_conflict_details(row, device, hard_conflicts, devices))
                    elif conflicts and normalized_action == "ASSIGN":
                        conflict_details.extend(self._identity_conflict_details(row, device, conflicts, devices))
                    elif conflicts and not note:
                        conflict_details.extend(self._identity_conflict_details(row, device, conflicts, devices))
                    previous_id = str(row.get("canonical_device_model_id") or "").strip() or None
                    if normalized_action == "MANUAL_ASSIGN":
                        decision_type = "MANUAL_ASSIGNMENT"
                    prior_assessment = row.get("identity_assessment")
                    if isinstance(prior_assessment, str):
                        try:
                            prior_assessment = json.loads(prior_assessment)
                        except json.JSONDecodeError:
                            prior_assessment = None
                    elif not isinstance(prior_assessment, dict):
                        prior_assessment = None
                    if normalized_action != "MANUAL_ASSIGN":
                        if previous_id and previous_id != canonical_device_model_id:
                            decision_type = "ASSIGNMENT_CORRECTION"
                        elif isinstance(prior_assessment, dict) and prior_assessment.get("canonicalDeviceId") == canonical_device_model_id:
                            decision_type = "SUGGESTION_CONFIRMATION"
                        else:
                            decision_type = "CATALOG_SELECTION"
                    generated_reason = {
                        "SUGGESTION_CONFIRMATION": "Administrator confirmed the suggested catalog model.",
                        "CATALOG_SELECTION": "Administrator selected a catalog model for this diagnostic result.",
                        "ASSIGNMENT_CORRECTION": "Administrator corrected the catalog model assignment.",
                        "MANUAL_ASSIGNMENT": "Administrator manually confirmed a catalog model despite a reported conflict.",
                    }[decision_type]
                    missing = sorted({
                        str(check.get("name"))
                        for candidate in assessment.get("candidates", [])
                        if candidate.get("deviceId") == canonical_device_model_id
                        for check in candidate.get("checks", [])
                        if check.get("state") == "MISSING"
                    })
                    assessment["decision"] = {
                        "method": "ADMIN",
                        "deviceId": canonical_device_model_id,
                        "decisionType": decision_type,
                        "reason": reason or generated_reason,
                        "adminId": admin_user_id,
                        "scope": operation_key,
                        "missing": missing,
                        "conflicts": conflicts,
                    }
                    reviewed_assessments[row["event_id"]] = (
                        json.dumps(assessment), assessment, reason or generated_reason,
                    )
                self._raise_identity_conflicts(normalized_action, code_conflict_details, conflict_details)
            target_state = "RESOLVED" if normalized_action in {"ASSIGN", "MANUAL_ASSIGN"} else (
                "NOT_IDENTIFIABLE" if normalized_action == "NOT_IDENTIFIABLE" else "UNRESOLVED"
            )
            audit_action = "ASSIGN" if normalized_action == "MANUAL_ASSIGN" else normalized_action
            for row in rows:
                reviewed = reviewed_assessments.get(row["event_id"])
                previous_id = str(row.get("canonical_device_model_id") or "").strip() or None
                # The admin decision lives only in the audit trail. A retry of
                # the identical latest decision (double submit, second tab)
                # returns success without a second decision or any write.
                latest = connection.execute(
                    """
                    SELECT action, new_canonical_device_model_id
                    FROM compatibility_identity_resolution_audit
                    WHERE event_id = %s
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (row["event_id"],),
                ).fetchone()
                if (
                    latest
                    and latest["action"] == audit_action
                    and latest["new_canonical_device_model_id"] == canonical_device_model_id
                    and previous_id == canonical_device_model_id
                    and row.get("identity_resolution_state") == target_state
                ):
                    continue
                if reviewed:
                    audit_reason = reviewed[2]
                elif reason:
                    audit_reason = reason
                elif normalized_action == "LEAVE_UNRESOLVED":
                    audit_reason = "Administrator left the identity unresolved."
                else:
                    audit_reason = "Administrator marked the identity as not identifiable."
                connection.execute(
                    f"""
                    UPDATE compatibility_evidence_event
                    SET canonical_device_model_id = %s,
                        identity_resolution_state = %s
                    WHERE event_id = %s
                    """,
                    (canonical_device_model_id, target_state, row["event_id"]),
                )
                connection.execute(
                    """
                    INSERT INTO compatibility_identity_resolution_audit (
                        event_id, previous_identity,
                        previous_canonical_device_model_id,
                        new_identity, new_canonical_device_model_id,
                        action, reason, note, corrected_by, assessment
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (row["event_id"], str(row.get("compatibility_identity") or "Identity unresolved"),
                     row.get("canonical_device_model_id"), new_identity,
                     canonical_device_model_id, audit_action,
                     audit_reason, note, admin_user_id, reviewed[0] if reviewed else None),
                )
            return len(rows)

    def auto_resolve_pending_identities(self, *, apply: bool = True) -> dict[str, int]:
        """Assign pending identities that the current assessment resolves.

        Covers the Identity review population (active, nonlocal, not excluded,
        no catalog model, unresolved, not a provider download failure).
        Results with any earlier identity decision keep that decision. Each assignment writes the same audit
        record as an administrator assignment, with no administrator and the
        full assessment; the intake assessment is never overwritten.
        """
        with self.connection() as connection:
            rows = list(connection.execute(
                """
                SELECT *, COALESCE(operation_id::text, 'legacy:' || event_id::text) AS operation_key,
                       EXISTS (
                           SELECT 1 FROM compatibility_identity_resolution_audit a
                           WHERE a.event_id = e.event_id
                       ) AS has_identity_decision
                FROM compatibility_evidence_event e
                WHERE diagnostic_status = 'ACTIVE'
                  AND is_local_test IS NOT TRUE
                  AND statistics_exclusion_code IS NULL
                  AND canonical_device_model_id IS NULL
                  AND upper(btrim(COALESCE(identity_resolution_state, ''))) IN ('', 'UNRESOLVED', 'PENDING')
                  AND NOT (
                      write_started IS FALSE
                      AND (failure_stage = 'download' OR failure_code = 'INSTALL_BLOCKED_DOWNLOAD_FAILED')
                  )
                ORDER BY event_id
                """ + (" FOR UPDATE SKIP LOCKED" if apply else ""),
            ).fetchall())
            summary = {"pendingResults": len(rows), "resolvedResults": 0, "exact": 0, "singleMatch": 0,
                       "notIdentifiable": 0,
                       "pendingOperations": len({row["operation_key"] for row in rows}), "clearedOperations": 0}
            if not rows:
                return summary
            devices = list(connection.execute("SELECT * FROM device_model").fetchall())
            mappings = list(connection.execute("SELECT * FROM device_identity_mapping").fetchall())
            by_id = {device["id"]: device for device in devices}
            corrections: dict[Any, list[dict[str, Any]]] = {}
            for correction in connection.execute(
                "SELECT * FROM device_identity_source_correction WHERE event_id = ANY(%s) ORDER BY id",
                ([row["event_id"] for row in rows],),
            ).fetchall():
                corrections.setdefault(correction["event_id"], []).append(correction)
            unresolved_operations = set()
            for row in rows:
                if row["has_identity_decision"]:
                    unresolved_operations.add(row["operation_key"])
                    continue
                event = apply_corrections(self._identity_event(row), corrections.get(row["event_id"], []))
                assessment = assess_identity(event, devices, mappings)
                device_id = assessment["canonicalDeviceId"]
                device = by_id.get(device_id)
                variants = indistinguishable_candidates(assessment) if device is None else []
                if variants:
                    # Variant unknown (owner 2026-11-16): the reported name and
                    # Garmin code fit several catalog variants and nothing
                    # reported can tell them apart.
                    summary["notIdentifiable"] += 1
                    if apply:
                        reason = "Automatically marked variant unknown: the reported name and Garmin code fit several catalog variants."
                        assessment["decision"] = {
                            "method": "AUTOMATIC", "deviceId": None,
                            "decisionType": "AUTOMATIC_VARIANT_UNKNOWN", "reason": reason,
                            "adminId": None, "scope": row["operation_key"],
                            "candidates": variants, "missing": [], "conflicts": [],
                        }
                        connection.execute(
                            """
                            UPDATE compatibility_evidence_event SET identity_resolution_state = 'NOT_IDENTIFIABLE'
                            WHERE event_id = %s AND canonical_device_model_id IS NULL
                            """,
                            (row["event_id"],),
                        )
                        connection.execute(
                            """
                            INSERT INTO compatibility_identity_resolution_audit (
                                event_id, previous_identity,
                                previous_canonical_device_model_id,
                                new_identity, new_canonical_device_model_id,
                                action, reason, note, corrected_by, assessment
                            ) VALUES (%s, %s, NULL, 'Identity not identifiable', NULL, 'NOT_IDENTIFIABLE', %s, NULL, NULL, %s::jsonb)
                            """,
                            (row["event_id"], str(row.get("compatibility_identity") or "Identity unresolved"),
                             reason, json.dumps(assessment)),
                        )
                    continue
                if device is None:
                    unresolved_operations.add(row["operation_key"])
                    continue
                summary["resolvedResults"] += 1
                summary["exact" if assessment["resolution"] == "EXACT" else "singleMatch"] += 1
                if not apply:
                    continue
                reason = ("Automatically assigned: every identity check matches."
                          if assessment["resolution"] == "EXACT" else
                          "Automatically assigned: one catalog model matches the reported name.")
                assessment["decision"] = {
                    "method": "AUTOMATIC",
                    "deviceId": device_id,
                    "decisionType": "AUTOMATIC_ASSIGNMENT",
                    "reason": reason,
                    "adminId": None,
                    "scope": row["operation_key"],
                    "missing": sorted({
                        str(check.get("name"))
                        for candidate in assessment["candidates"] if candidate["deviceId"] == device_id
                        for check in candidate["checks"] if check.get("state") == "MISSING"
                    }),
                    "conflicts": [],
                }
                new_identity = f"{device['model']} · {device['variant']}" if device.get("variant") else str(device["model"])
                connection.execute(
                    """
                    UPDATE compatibility_evidence_event
                    SET canonical_device_model_id = %s, identity_resolution_state = 'RESOLVED'
                    WHERE event_id = %s AND canonical_device_model_id IS NULL
                    """,
                    (device_id, row["event_id"]),
                )
                connection.execute(
                    """
                    INSERT INTO compatibility_identity_resolution_audit (
                        event_id, previous_identity,
                        previous_canonical_device_model_id,
                        new_identity, new_canonical_device_model_id,
                        action, reason, note, corrected_by, assessment
                    ) VALUES (%s, %s, NULL, %s, %s, 'ASSIGN', %s, NULL, NULL, %s::jsonb)
                    """,
                    (row["event_id"], str(row.get("compatibility_identity") or "Identity unresolved"),
                     new_identity, device_id, reason, json.dumps(assessment)),
                )
            summary["clearedOperations"] = summary["pendingOperations"] - len(unresolved_operations)
            return summary

    @staticmethod
    def _raise_identity_conflicts(
        action: str, code_conflicts: list[dict[str, Any]], conflicts: list[dict[str, Any]],
    ) -> None:
        """Refuse an assignment that contradicts reported facts.

        A reviewed Garmin XML part number or USB code link is a hard fact
        (owner decision 2026-11-16): no action overrides it, only a review of
        the code link itself. Other contradictions (name, size, screen,
        Solar, inReach) need ``MANUAL_ASSIGN`` with a written reason.
        """
        if code_conflicts:
            raise IdentityResolutionError(
                "identity_code_conflict",
                "The Garmin code of this watch names a different catalog model.",
                details={"conflicts": code_conflicts},
            )
        if conflicts and action == "MANUAL_ASSIGN":
            raise IdentityResolutionError(
                "identity_manual_reason_required",
                "Write why this manual assignment is correct.",
                details={"conflicts": conflicts},
            )
        if conflicts:
            raise IdentityResolutionError(
                "identity_conflict_manual_required",
                "The selected model conflicts with reported information. Use manual assignment to confirm it.",
                details={"conflicts": conflicts},
            )

    @staticmethod
    def _identity_conflict_details(
        row: dict[str, Any], device: dict[str, Any], conflicts: list[dict[str, Any]],
        devices: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Build bounded, non-diagnostic details safe for the identity API."""
        by_id = {str(item.get("id") or ""): item for item in devices}

        def safe(value: Any, limit: int = 200) -> Any:
            if value is None or isinstance(value, (bool, int, float)):
                return value
            text = str(value)
            text = "".join(char if 32 <= ord(char) != 127 else " " for char in text)
            return text.strip()[:limit]

        def model_label(item: dict[str, Any] | None) -> str:
            if not item:
                return "Catalog model unavailable"
            model = safe(item.get("model")) or "Unknown model"
            variant = safe(item.get("variant"))
            return f"{model} · {variant}" if variant else str(model)

        result = {"eventId": safe(row.get("event_id"))}
        if row.get("operation_id") is not None:
            result["operationId"] = safe(row.get("operation_id"))
        if row.get("map_result_index") is not None:
            result["mapResultIndex"] = row.get("map_result_index")
        selected_model = model_label(device)
        details = []
        for conflict in conflicts:
            mapping_ids = [str(value) for value in conflict.get("mappingDeviceIds") or []]
            detail = {
                "field": safe(conflict.get("field")),
                "reported": safe(conflict.get("reportedRaw", conflict.get("reported"))),
                "source": safe(conflict.get("source")),
                "selected": safe(conflict.get("selected")),
                "selectedModel": selected_model,
                "result": result,
            }
            if mapping_ids:
                detail["mappingModels"] = [model_label(by_id.get(mapping_id)) for mapping_id in mapping_ids]
            details.append(detail)
        return details

    def catalog_snapshot(self) -> tuple[list[dict[str, Any]], datetime]:
        query = """
            SELECT
                p.id AS provider_id,
                p.name AS provider_name,
                p.adapter_id AS provider_adapter_id,
                p.status AS provider_status,
                p.first_activated_at AS provider_first_activated_at,
                p.website AS provider_website,
                COALESCE(p.license, p.license_information) AS provider_license_information,
                p.attribution AS provider_attribution,
                p.license_url AS provider_license_url,
                COALESCE(h.status, 'UNKNOWN') AS provider_health,
                h.download_status AS provider_download_health,
                p.health_check_interval_hours, p.health_retry_not_before,
                h.checked_at AS provider_last_checked_at,
                p.last_catalog_sync AS provider_last_catalog_sync,
                package.id AS package_id,
                package.downloads_disabled,
                package.provider_region_id,
                package.canonical_region_id,
                package.map_type, package.geographic_region_id,
                package.country_codes, package.region_kind,
                package.name AS package_name,
                package.region AS package_region,
                package.country AS package_country,
                package.release,
                package.release_id,
                package.version_label,
                package.generated_at,
                package.source_updated_at AS package_source_updated_at,
                package.availability,
                artifact.id AS artifact_id,
                artifact.kind AS artifact_kind,
                artifact.source_url AS artifact_source_url,
                artifact.size_bytes AS artifact_size_bytes,
                artifact.install_size_bytes AS artifact_install_size_bytes,
                artifact.checksum_sha256 AS artifact_checksum_sha256,
                artifact.content_type AS artifact_content_type,
                artifact.required AS artifact_required,
                artifact.validation_status AS artifact_validation_status,
                artifact.source_updated_at AS artifact_source_updated_at,
                artifact.install_payload_path AS artifact_install_payload_path,
                artifact.source_proof AS artifact_source_proof,
                changes.changed_at AS provider_changed_at
            FROM map_provider AS p
            LEFT JOIN map_package AS package ON package.provider_id = p.id
                AND package.availability <> 'RETIRED'
            LEFT JOIN map_artifact AS artifact ON artifact.package_id = package.id
            -- Per-provider latest change: a closed projection's updatedAt,
            -- Last-Modified and ETag never move for a provider outside it.
            LEFT JOIN (
                SELECT provider_id, MAX(changed_at) AS changed_at
                FROM (
                    SELECT id AS provider_id, updated_at AS changed_at FROM map_provider
                    UNION ALL
                    SELECT provider_id, updated_at FROM map_package
                    UNION ALL
                    SELECT owner.provider_id, item.updated_at
                    FROM map_artifact AS item
                    JOIN map_package AS owner ON owner.id = item.package_id
                    UNION ALL
                    SELECT provider_id, checked_at FROM provider_health_check
                ) AS provider_changes
                GROUP BY provider_id
            ) AS changes ON changes.provider_id = p.id
            LEFT JOIN LATERAL (
                SELECT ph.status, ph.checked_at, ph.download_status
                FROM provider_health_check AS ph
                WHERE ph.provider_id = p.id
                ORDER BY ph.checked_at DESC, ph.id DESC
                LIMIT 1
            ) AS h ON TRUE
            ORDER BY p.id, package.id, artifact.kind
        """
        updated_at_query = """
            SELECT COALESCE(MAX(changed_at), TIMESTAMPTZ 'epoch') AS updated_at
            FROM (
                SELECT updated_at AS changed_at FROM map_provider
                UNION ALL
                SELECT updated_at AS changed_at FROM map_package
                UNION ALL
                SELECT updated_at AS changed_at FROM map_artifact
                UNION ALL
                SELECT checked_at AS changed_at FROM provider_health_check
            ) AS changes
        """
        with self.connection() as connection:
            rows = list(connection.execute(query).fetchall())
            updated_row = connection.execute(updated_at_query).fetchone()

        updated_at = updated_row["updated_at"]
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        return rows, updated_at

    def upsert_collected_maps(self, records: list[CollectedMap]) -> None:
        if not records:
            raise ValueError("collector returned no records")

        provider_query = """
            INSERT INTO map_provider (
                id, name, adapter_id, status, website, license, license_information,
                attribution, license_url, last_catalog_sync, first_activated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, now(), now())
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name,
                adapter_id = EXCLUDED.adapter_id,
                website = EXCLUDED.website,
                license = EXCLUDED.license,
                license_information = EXCLUDED.license_information,
                attribution = EXCLUDED.attribution,
                license_url = EXCLUDED.license_url,
                last_catalog_sync = now(),
                updated_at = CASE
                    WHEN (
                        map_provider.adapter_id,
                        map_provider.name,
                        map_provider.website,
                        map_provider.license,
                        map_provider.license_information,
                        map_provider.attribution,
                        map_provider.license_url
                    ) IS DISTINCT FROM (
                        EXCLUDED.adapter_id,
                        EXCLUDED.name,
                        EXCLUDED.website,
                        EXCLUDED.license,
                        EXCLUDED.license_information,
                        EXCLUDED.attribution,
                        EXCLUDED.license_url
                    ) THEN now()
                    ELSE map_provider.updated_at
                END
        """
        map_query = """
            INSERT INTO map (
                id, provider_id, name, region, country, identifier, managed_by_terento
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                provider_id = EXCLUDED.provider_id,
                name = EXCLUDED.name,
                region = EXCLUDED.region,
                country = EXCLUDED.country,
                identifier = EXCLUDED.identifier,
                managed_by_terento = EXCLUDED.managed_by_terento,
                updated_at = CASE
                    WHEN (
                        map.provider_id,
                        map.name,
                        map.region,
                        map.country,
                        map.identifier,
                        map.managed_by_terento
                    ) IS DISTINCT FROM (
                        EXCLUDED.provider_id,
                        EXCLUDED.name,
                        EXCLUDED.region,
                        EXCLUDED.country,
                        EXCLUDED.identifier,
                        EXCLUDED.managed_by_terento
                    ) THEN now()
                    ELSE map.updated_at
                END
        """
        version_query = """
            INSERT INTO map_version (
                map_id, version_year, version_month, raw_version,
                file_size_bytes, download_size_bytes, install_size_bytes,
                install_payload_path, size_measurement_method, size_measured_at,
                size_measurement_warning, source_url, release_date, checksum_sha256,
                detected_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now(), now()
            )
            ON CONFLICT (map_id, version_year, version_month) DO UPDATE SET
                raw_version = EXCLUDED.raw_version,
                file_size_bytes = COALESCE(EXCLUDED.file_size_bytes, map_version.file_size_bytes),
                download_size_bytes = COALESCE(
                    EXCLUDED.download_size_bytes,
                    EXCLUDED.file_size_bytes,
                    map_version.download_size_bytes,
                    map_version.file_size_bytes
                ),
                install_size_bytes = COALESCE(
                    EXCLUDED.install_size_bytes,
                    map_version.install_size_bytes
                ),
                install_payload_path = CASE
                    WHEN EXCLUDED.install_size_bytes IS NOT NULL
                    THEN EXCLUDED.install_payload_path
                    ELSE map_version.install_payload_path
                END,
                size_measurement_method = COALESCE(
                    EXCLUDED.size_measurement_method,
                    map_version.size_measurement_method
                ),
                size_measured_at = COALESCE(
                    EXCLUDED.size_measured_at,
                    map_version.size_measured_at
                ),
                size_measurement_warning = EXCLUDED.size_measurement_warning,
                source_url = EXCLUDED.source_url,
                release_date = EXCLUDED.release_date,
                checksum_sha256 = EXCLUDED.checksum_sha256,
                detected_at = now(),
                updated_at = CASE
                    WHEN (
                        map_version.raw_version,
                        map_version.file_size_bytes,
                        map_version.download_size_bytes,
                        map_version.install_size_bytes,
                        map_version.install_payload_path,
                        map_version.source_url,
                        map_version.release_date,
                        map_version.checksum_sha256
                    ) IS DISTINCT FROM (
                        EXCLUDED.raw_version,
                        COALESCE(EXCLUDED.file_size_bytes, map_version.file_size_bytes),
                        COALESCE(
                            EXCLUDED.download_size_bytes,
                            EXCLUDED.file_size_bytes,
                            map_version.download_size_bytes,
                            map_version.file_size_bytes
                        ),
                        COALESCE(EXCLUDED.install_size_bytes, map_version.install_size_bytes),
                        CASE
                            WHEN EXCLUDED.install_size_bytes IS NOT NULL
                            THEN EXCLUDED.install_payload_path
                            ELSE map_version.install_payload_path
                        END,
                        EXCLUDED.source_url,
                        EXCLUDED.release_date,
                        EXCLUDED.checksum_sha256
                    ) THEN now()
                    ELSE map_version.updated_at
                END
        """

        package_query = """
            INSERT INTO map_package (
                id, provider_id, legacy_map_id, provider_region_id,
                canonical_region_id, name, region, country, release,
                release_id, version_label, source_updated_at, availability,
                updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                'AVAILABLE', now()
            )
            ON CONFLICT (id) DO UPDATE SET
                provider_id = EXCLUDED.provider_id,
                legacy_map_id = EXCLUDED.legacy_map_id,
                provider_region_id = EXCLUDED.provider_region_id,
                canonical_region_id = EXCLUDED.canonical_region_id,
                name = EXCLUDED.name,
                region = EXCLUDED.region,
                country = EXCLUDED.country,
                release = EXCLUDED.release,
                release_id = EXCLUDED.release_id,
                version_label = EXCLUDED.version_label,
                source_updated_at = EXCLUDED.source_updated_at,
                availability = 'AVAILABLE',
                updated_at = CASE
                    WHEN (
                        map_package.provider_id, map_package.provider_region_id,
                        map_package.canonical_region_id, map_package.name,
                        map_package.region, map_package.country, map_package.release,
                        map_package.release_id, map_package.version_label,
                        map_package.source_updated_at, map_package.availability
                    ) IS DISTINCT FROM (
                        EXCLUDED.provider_id, EXCLUDED.provider_region_id,
                        EXCLUDED.canonical_region_id, EXCLUDED.name,
                        EXCLUDED.region, EXCLUDED.country, EXCLUDED.release,
                        EXCLUDED.release_id, EXCLUDED.version_label,
                        EXCLUDED.source_updated_at, 'AVAILABLE'
                    ) THEN now()
                    ELSE map_package.updated_at
                END
        """
        artifact_query = """
            INSERT INTO map_artifact (
                id, package_id, kind, source_url, size_bytes, install_size_bytes,
                checksum_sha256, content_type, required, validation_status,
                install_payload_path, source_updated_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now()
            )
            ON CONFLICT (id) DO UPDATE SET
                source_url = EXCLUDED.source_url,
                size_bytes = EXCLUDED.size_bytes,
                install_size_bytes = COALESCE(EXCLUDED.install_size_bytes, map_artifact.install_size_bytes),
                checksum_sha256 = EXCLUDED.checksum_sha256,
                content_type = EXCLUDED.content_type,
                required = EXCLUDED.required,
                validation_status = EXCLUDED.validation_status,
                install_payload_path = COALESCE(EXCLUDED.install_payload_path, map_artifact.install_payload_path),
                source_updated_at = EXCLUDED.source_updated_at,
                updated_at = now()
        """

        with self.connection() as connection:
            for record in records:
                connection.execute(
                    provider_query,
                    (
                        record.provider.id,
                        record.provider.name,
                        record.provider.id,
                        "ACTIVE",
                        record.provider.website,
                        record.provider.license_information,
                        record.provider.license_information,
                        record.provider.attribution,
                        record.provider.license_url,
                    ),
                )
                connection.execute(
                    map_query,
                    (
                        record.map.id,
                        record.map.provider_id,
                        record.map.name,
                        record.map.region,
                        record.map.country,
                        record.map.identifier,
                        record.map.managed_by_terento,
                    ),
                )
                connection.execute(
                    version_query,
                    (
                        record.map.id,
                        record.version.year,
                        record.version.month,
                        record.raw_version,
                        record.file_size_bytes,
                        record.download_size_bytes,
                        record.install_size_bytes,
                        record.install_payload_path,
                        record.size_measurement_method,
                        record.size_measured_at,
                        record.size_measurement_warning,
                        record.source_url,
                        record.release_date,
                        record.checksum_sha256,
                    ),
                )
                normalized_release = f"{record.version.year:04d}-{record.version.month:02d}"
                connection.execute(
                    package_query,
                    (
                        record.map.id,
                        record.provider.id,
                        record.map.id,
                        record.map.identifier,
                        record.map.region,
                        record.map.name,
                        record.map.region,
                        record.map.country,
                        normalized_release,
                        record.raw_version,
                        record.raw_version,
                        record.release_date,
                    ),
                )
                download_size = record.download_size_bytes or record.file_size_bytes
                if download_size is not None:
                    connection.execute(
                        artifact_query,
                        (
                            f"{record.map.id}-main",
                            record.map.id,
                            "main",
                            record.source_url,
                            download_size,
                            record.install_size_bytes,
                            record.checksum_sha256,
                            "application/zip",
                            True,
                            "VALIDATED" if record.install_size_bytes is not None else "NOT_VALIDATED",
                            record.install_payload_path,
                            record.release_date,
                        ),
                    )
                    connection.execute(
                        """
                        INSERT INTO provider_source (provider_id, source_type, source_url, last_checked_at)
                        VALUES (%s, 'DOWNLOAD', %s, now())
                        ON CONFLICT (provider_id, source_type, source_url)
                        DO UPDATE SET last_checked_at = now(), updated_at = now()
                        """,
                        (record.provider.id, record.source_url),
                    )

    def ensure_provider_definition(
        self, definition: ProviderDefinition, *, status: str | None = None
    ) -> None:
        """Register only metadata for a known, prebuilt provider adapter."""

        with self.connection() as connection:
            connection.execute(
                """
                INSERT INTO map_provider (
                    id, name, adapter_id, status, website,
                    license, license_information, attribution, license_url,
                    first_activated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                    CASE WHEN %s = 'ACTIVE' THEN now() END)
                ON CONFLICT (id) DO UPDATE SET
                    name = EXCLUDED.name,
                    adapter_id = EXCLUDED.adapter_id,
                    website = EXCLUDED.website,
                    license = EXCLUDED.license,
                    license_information = EXCLUDED.license_information,
                    attribution = EXCLUDED.attribution,
                    license_url = EXCLUDED.license_url,
                    updated_at = CASE
                        WHEN (
                            map_provider.name, map_provider.adapter_id,
                            map_provider.website, map_provider.license,
                            map_provider.license_information,
                            map_provider.attribution, map_provider.license_url
                        ) IS DISTINCT FROM (
                            EXCLUDED.name, EXCLUDED.adapter_id,
                            EXCLUDED.website, EXCLUDED.license, EXCLUDED.license_information,
                            EXCLUDED.attribution, EXCLUDED.license_url
                        ) THEN now()
                        ELSE map_provider.updated_at
                    END
                """,
                (
                    definition.id,
                    definition.name,
                    definition.adapter_id,
                    status or definition.default_status,
                    definition.website,
                    definition.license,
                    definition.license,
                    definition.attribution,
                    definition.license_url,
                    status or definition.default_status,
                ),
            )
            connection.execute(
                """
                INSERT INTO provider_source (provider_id, source_type, source_url)
                VALUES (%s, 'WEBSITE', %s), (%s, 'CATALOG', %s), (%s, 'LICENSE', %s)
                ON CONFLICT (provider_id, source_type, source_url) DO NOTHING
                """,
                (
                    definition.id, definition.website,
                    definition.id, definition.catalog_url,
                    definition.id, definition.license_url,
                ),
            )

    def begin_catalog_collection(self, provider_id: str) -> int:
        with self.connection() as connection:
            row = connection.execute(
                """
                INSERT INTO catalog_collection_run (provider_id, status)
                VALUES (%s, 'RUNNING')
                RETURNING id
                """,
                (provider_id,),
            ).fetchone()
        return int(row["id"])

    def finish_catalog_collection(
        self,
        run_id: int,
        *,
        status: str,
        package_count: int = 0,
        artifact_count: int = 0,
        error_code: str | None = None,
        error_detail: str | None = None,
        latest_release: str | None = None,
        catalog_fingerprint: str | None = None,
        audit: dict[str, Any] | None = None,
    ) -> None:
        with self.connection() as connection:
            previous = None
            if status == "SUCCEEDED" and catalog_fingerprint:
                previous = connection.execute(
                    """
                    SELECT previous.catalog_fingerprint
                    FROM catalog_collection_run current_run
                    LEFT JOIN LATERAL (
                        SELECT catalog_fingerprint
                        FROM catalog_collection_run
                        WHERE provider_id = current_run.provider_id
                          AND id <> current_run.id
                          AND status = 'SUCCEEDED'
                          AND catalog_fingerprint IS NOT NULL
                        ORDER BY finished_at DESC, id DESC
                        LIMIT 1
                    ) previous ON TRUE
                    WHERE current_run.id = %s
                    """,
                    (run_id,),
                ).fetchone()
            previous_fingerprint = previous.get("catalog_fingerprint") if previous else None
            release_change_detected = bool(
                previous_fingerprint
                and catalog_fingerprint
                and previous_fingerprint != catalog_fingerprint
            )
            connection.execute(
                """
                UPDATE catalog_collection_run
                SET finished_at = now(), status = %s, package_count = %s,
                    artifact_count = %s, error_code = %s, error_detail = %s,
                    latest_release = %s, catalog_fingerprint = %s,
                    release_change_detected = %s
                WHERE id = %s
                """,
                (
                    status, package_count, artifact_count, error_code, error_detail,
                    latest_release, catalog_fingerprint, release_change_detected, run_id,
                ),
            )
            if audit:
                self._insert_admin_audit(connection, **audit)

    def upsert_provider_snapshot(self, snapshot: ProviderSnapshot, *, run_id: int | None = None) -> None:
        """Persist a complete metadata snapshot without storing map payloads."""

        definition = snapshot.definition
        self.ensure_provider_definition(definition)
        with self.connection() as connection:
            previous_packages = {
                row['id']: row for row in connection.execute(
                    "SELECT id, release, source_updated_at FROM map_package WHERE provider_id = %s",
                    (definition.id,),
                ).fetchall()
            }
            changes = []
            for package in snapshot.packages:
                before = previous_packages.get(package.id)
                if before and (before.get('release') != package.release or before.get('source_updated_at') != package.source_updated_at):
                    changes.append({'packageId': package.id, 'region': package.region,
                                    'previousRelease': before.get('release'), 'release': package.release,
                                    'sourceUpdatedAt': package.source_updated_at.isoformat() if package.source_updated_at else None})
            if run_id is not None:
                new_count = len({package.id for package in snapshot.packages} - previous_packages.keys())
                updated_count = len({item['packageId'] for item in changes})
                recorded = connection.execute(
                    """UPDATE catalog_collection_run
                       SET new_package_count = %s, updated_package_count = %s
                       WHERE id = %s AND provider_id = %s AND status = 'RUNNING'
                       RETURNING id""",
                    (new_count, updated_count, run_id, definition.id),
                ).fetchone()
                if recorded is None:
                    raise ValueError("collection run does not match provider or is not running")
            if changes:
                self._insert_admin_audit(connection, admin_user_id=None,
                    action='CATALOG_RELEASES_UPDATED', provider_id=definition.id,
                    reason=f"{len(changes)} map releases changed during catalog collection",
                    details={'collectedAt': snapshot.collected_at.isoformat(), 'packages': changes})
            connection.execute(
                """
                UPDATE map_provider
                SET last_catalog_sync = %s, updated_at = now()
                WHERE id = %s
                """,
                (snapshot.collected_at, definition.id),
            )
            for package in snapshot.packages:
                connection.execute(
                    """
                    INSERT INTO map_package (
                        id, provider_id, provider_region_id, canonical_region_id,
                        name, region, country, release, release_id, version_label,
                        generated_at, source_updated_at, availability,
                        map_type, geographic_region_id, country_codes, region_kind, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, now())
                    ON CONFLICT (id) DO UPDATE SET
                        provider_id = EXCLUDED.provider_id,
                        provider_region_id = EXCLUDED.provider_region_id,
                        canonical_region_id = EXCLUDED.canonical_region_id,
                        name = EXCLUDED.name,
                        region = EXCLUDED.region,
                        country = EXCLUDED.country,
                        release = EXCLUDED.release,
                        release_id = EXCLUDED.release_id,
                        version_label = EXCLUDED.version_label,
                        generated_at = EXCLUDED.generated_at,
                        source_updated_at = EXCLUDED.source_updated_at,
                        availability = EXCLUDED.availability,
                        map_type = EXCLUDED.map_type,
                        geographic_region_id = EXCLUDED.geographic_region_id,
                        country_codes = EXCLUDED.country_codes,
                        region_kind = EXCLUDED.region_kind,
                        updated_at = now()
                    """,
                    (
                        package.id, definition.id, package.provider_region_id,
                        package.canonical_region_id, package.name, package.region,
                        package.country, package.release, package.release_id,
                        package.version_label, package.generated_at,
                        package.source_updated_at, package.availability,
                        package.map_type, package.geographic_region_id,
                        json.dumps(package.country_codes), package.region_kind,
                    ),
                )
                for artifact in package.artifacts:
                    check = artifact.last_check or {
                        "status": artifact.validation_status,
                        "checkedAt": snapshot.collected_at.isoformat(),
                        "message": "Source validation passed." if artifact.validation_status == "VALIDATED" else "The collector could not validate this source. Recheck for details.",
                    }
                    connection.execute(
                        """
                        INSERT INTO map_artifact (
                            id, package_id, kind, source_url, size_bytes,
                            install_size_bytes, checksum_sha256, content_type,
                            required, validation_status, install_payload_path,
                            source_updated_at, source_proof, last_check, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, now())
                        ON CONFLICT (id) DO UPDATE SET
                            package_id = EXCLUDED.package_id,
                            kind = EXCLUDED.kind,
                            source_url = EXCLUDED.source_url,
                            size_bytes = EXCLUDED.size_bytes,
                            install_size_bytes = EXCLUDED.install_size_bytes,
                            checksum_sha256 = EXCLUDED.checksum_sha256,
                            content_type = EXCLUDED.content_type,
                            required = EXCLUDED.required,
                            validation_status = EXCLUDED.validation_status,
                            install_payload_path = EXCLUDED.install_payload_path,
                            source_updated_at = EXCLUDED.source_updated_at,
                            source_proof = EXCLUDED.source_proof,
                            last_check = EXCLUDED.last_check,
                            updated_at = now()
                        """,
                        (
                            artifact.id, package.id, artifact.kind, artifact.source_url,
                            artifact.size_bytes, artifact.install_size_bytes,
                            artifact.checksum_sha256, artifact.content_type,
                            artifact.required, artifact.validation_status,
                            artifact.install_payload_path, artifact.source_updated_at,
                            json.dumps(artifact.source_proof) if artifact.source_proof else None,
                            json.dumps(check),
                        ),
                    )
                    connection.execute("INSERT INTO provider_artifact_check(artifact_id,result) VALUES(%s,%s::jsonb)", (artifact.id,json.dumps(check)))
                    connection.execute(
                        """
                        INSERT INTO provider_source (
                            provider_id, source_type, source_url, last_checked_at
                        ) VALUES (%s, 'DOWNLOAD', %s, now())
                        ON CONFLICT (provider_id, source_type, source_url)
                        DO UPDATE SET last_checked_at = now(), updated_at = now()
                        """,
                        (definition.id, artifact.source_url),
                    )

            if definition.id in {"opentopomap", "maprando", "bbbike", "osmapa", "luckymaps", "openfietsmap", "tmz"}:
                # A complete provider snapshot retires only that provider's stale
                # package/artifact metadata. It never touches map binaries or
                # another provider's records.
                package_ids = [package.id for package in snapshot.packages]
                artifact_ids = [
                    artifact.id
                    for package in snapshot.packages
                    for artifact in package.artifacts
                ]
                connection.execute(
                    """
                    DELETE FROM map_artifact
                    WHERE package_id IN (
                        SELECT id FROM map_package WHERE provider_id = %s
                    ) AND NOT (id = ANY(%s))
                    """,
                    (definition.id, artifact_ids),
                )
                connection.execute(
                    """
                    UPDATE map_package
                    SET availability = 'RETIRED', updated_at = now()
                    WHERE provider_id = %s AND NOT (id = ANY(%s))
                    """,
                    (definition.id, package_ids),
                )

    def provider_rows(self) -> list[dict[str, Any]]:
        query = """
            SELECT
                p.id AS provider_id, p.name AS provider_name,
                p.adapter_id, p.status, p.website, p.health_check_interval_hours, p.health_retry_not_before,
                COALESCE(p.license, p.license_information) AS license_information,
                p.attribution, p.license_url, p.last_catalog_sync,
                h.status AS health, h.checked_at AS last_checked_at,
                h.error_code AS last_error,
                latest_run.started_at AS last_collection_attempt_at,
                latest_run.finished_at AS last_collection_finished_at,
                latest_run.status AS last_collection_status,
                latest_run.error_code AS last_collection_error_code,
                latest_run.error_detail AS last_collection_error_detail,
                latest_success.finished_at AS last_collection_success_at,
                COALESCE(pc.newest_package_release, latest_success.latest_release) AS latest_release,
                pc.package_releases,
                latest_change.finished_at AS latest_release_detected_at,
                COALESCE(pc.active_package_count, 0) AS active_package_count,
                COALESCE(pc.affected_package_count, 0) AS affected_package_count,
                COALESCE(pc.problematic_source_count, 0) AS problematic_source_count,
                COALESCE(pc.affected_package_count, 0) AS broken_package_count,
                COALESCE(pc.problematic_source_count, 0) AS broken_url_count
            FROM map_provider AS p
            LEFT JOIN LATERAL (
                SELECT ph.status, ph.checked_at, ph.error_code
                FROM provider_health_check AS ph
                WHERE ph.provider_id = p.id
                ORDER BY ph.checked_at DESC, ph.id DESC
                LIMIT 1
            ) AS h ON TRUE
            LEFT JOIN LATERAL (
                SELECT started_at, finished_at, status, error_code, error_detail
                FROM catalog_collection_run
                WHERE provider_id = p.id
                ORDER BY started_at DESC, id DESC
                LIMIT 1
            ) AS latest_run ON TRUE
            LEFT JOIN LATERAL (
                SELECT finished_at, latest_release
                FROM catalog_collection_run
                WHERE provider_id = p.id AND status = 'SUCCEEDED'
                ORDER BY finished_at DESC, id DESC
                LIMIT 1
            ) AS latest_success ON TRUE
            LEFT JOIN LATERAL (
                SELECT finished_at
                FROM catalog_collection_run
                WHERE provider_id = p.id
                  AND status = 'SUCCEEDED'
                  AND release_change_detected = TRUE
                ORDER BY finished_at DESC, id DESC
                LIMIT 1
            ) AS latest_change ON TRUE
            LEFT JOIN LATERAL (
                SELECT
                    max(mp.release) FILTER (WHERE mp.availability <> 'RETIRED') AS newest_package_release,
                    array_agg(DISTINCT mp.release ORDER BY mp.release) FILTER (
                        WHERE mp.availability <> 'RETIRED' AND mp.release IS NOT NULL
                    ) AS package_releases,
                    count(DISTINCT mp.id) FILTER (WHERE mp.availability = 'AVAILABLE')
                        AS active_package_count,
                    count(DISTINCT mp.id) FILTER (
                        WHERE mp.availability <> 'RETIRED'
                          AND EXISTS (
                            SELECT 1 FROM map_artifact ma_current
                            WHERE ma_current.package_id = mp.id
                              AND ma_current.validation_status IN ('FAILED', 'UNAVAILABLE')
                          )
                    ) AS affected_package_count,
                    count(DISTINCT ma.source_url) FILTER (
                        WHERE mp.availability <> 'RETIRED'
                          AND ma.source_url IS NOT NULL
                          AND ma.validation_status IN ('FAILED', 'UNAVAILABLE')
                    ) AS problematic_source_count
                FROM map_package mp
                LEFT JOIN map_artifact ma ON ma.package_id = mp.id
                WHERE mp.provider_id = p.id
            ) AS pc ON TRUE
            ORDER BY p.name, p.id
        """
        with self.connection() as connection:
            return list(connection.execute(query).fetchall())

    def provider_detail(self, provider_id: str) -> dict[str, Any] | None:
        with self.connection() as connection:
            provider = connection.execute(
                """
                SELECT id AS provider_id, name AS provider_name, adapter_id, status,
                       website, COALESCE(license, license_information) AS license_information,
                       attribution, license_url,
                       last_catalog_sync, health_check_interval_hours, health_retry_not_before
                FROM map_provider WHERE id = %s
                """,
                (provider_id,),
            ).fetchone()
            if provider is None:
                return None
            provider["sources"] = list(connection.execute(
                """
                SELECT ps.source_type, ps.source_url, ps.enabled, ps.last_checked_at,
                       CASE WHEN EXISTS(SELECT 1 FROM map_artifact a JOIN map_package p ON p.id=a.package_id WHERE a.source_url=ps.source_url AND p.availability <> 'RETIRED' AND a.validation_status IN ('FAILED','UNAVAILABLE')) THEN 'UNAVAILABLE' ELSE 'UNKNOWN' END AS validation_status
                FROM provider_source ps WHERE provider_id = %s
                ORDER BY source_type, source_url
                """,
                (provider_id,),
            ).fetchall())
            provider["packages"] = list(connection.execute(
                """
                SELECT mp.id, mp.name, mp.region, mp.release, mp.availability,
                       mp.downloads_disabled, mp.downloads_disabled_reason,
                       count(ma.id) AS artifact_count,
                       COALESCE(jsonb_agg(jsonb_build_object(
                           'id', ma.id, 'kind', ma.kind, 'source_url', ma.source_url, 'last_check', ma.last_check,
                           'size_bytes', ma.size_bytes, 'install_size_bytes', ma.install_size_bytes,
                           'validation_status', ma.validation_status, 'source_updated_at', ma.source_updated_at
                       ) ORDER BY ma.kind) FILTER (WHERE ma.id IS NOT NULL), '[]'::jsonb) AS artifacts,
                       count(ma.id) FILTER (WHERE ma.kind = 'main')
                           AS main_artifact_count,
                       count(ma.id) FILTER (WHERE ma.validation_status IN ('FAILED', 'UNAVAILABLE'))
                           AS broken_artifact_count,
                       count(ma.id) FILTER (
                           WHERE ma.required AND ma.validation_status <> 'VALIDATED'
                       )
                           AS unvalidated_artifact_count
                FROM map_package mp
                LEFT JOIN map_artifact ma ON ma.package_id = mp.id
                WHERE mp.provider_id = %s
                GROUP BY mp.id
                ORDER BY mp.id
                """,
                (provider_id,),
            ).fetchall())
            provider["health"] = connection.execute(
                """
                SELECT * FROM provider_health_check
                WHERE provider_id = %s
                ORDER BY checked_at DESC, id DESC LIMIT 1
                """,
                (provider_id,),
            ).fetchone()
            provider["health_history"] = list(connection.execute(
                """
                SELECT * FROM provider_health_check
                WHERE provider_id = %s AND checked_at >= now() - interval '30 days'
                ORDER BY checked_at DESC, id DESC
                LIMIT 11
                """,
                (provider_id,),
            ).fetchall())
            return provider

    def prune_provider_health_history(self):
        with self.connection() as connection:
            return connection.execute("""DELETE FROM provider_health_check h
                WHERE checked_at < now() - interval '30 days'
                  AND EXISTS (SELECT 1 FROM provider_health_check newer
                    WHERE newer.provider_id=h.provider_id AND
                    (newer.checked_at,newer.id) > (h.checked_at,h.id))""").rowcount

    def due_provider_health_checks(self, provider_id=None):
        with self.connection() as connection:
            return list(connection.execute("""
                SELECT p.id FROM map_provider p
                LEFT JOIN LATERAL (SELECT checked_at, artifact_count FROM provider_health_check
                    WHERE provider_id=p.id ORDER BY checked_at DESC,id DESC LIMIT 1) h ON TRUE
                WHERE p.status='ACTIVE' AND (%s::text IS NULL OR p.id=%s)
                  AND (p.health_retry_not_before IS NULL OR p.health_retry_not_before <= now())
                  AND (h.checked_at IS NULL OR h.checked_at +
                       p.health_check_interval_hours * interval '1 hour' <= now()
                       -- A check that had no download to sample is superseded by
                       -- the first successful collection after it.
                       OR (h.artifact_count = 0 AND EXISTS (
                           SELECT 1 FROM catalog_collection_run r
                           WHERE r.provider_id = p.id AND r.status = 'SUCCEEDED'
                             AND r.package_count > 0 AND r.finished_at > h.checked_at)))
                ORDER BY h.checked_at NULLS FIRST, p.id
            """, (provider_id, provider_id)).fetchall())

    def set_provider_health_interval(self, provider_id, hours, admin_user_id, request_id):
        if type(hours) is not int or hours not in (1, 6, 24):
            raise ValueError('invalid_health_interval')
        from .provider_catalog import KNOWN_PROVIDER_DEFINITIONS
        definition = KNOWN_PROVIDER_DEFINITIONS.get(provider_id)
        if definition is not None and definition.one_page_read_a_day and hours != 24:
            # The source author allows one check a day.
            raise ValueError('invalid_health_interval')
        with self.connection() as connection:
            row = connection.execute("UPDATE map_provider SET health_check_interval_hours=%s, updated_at=now() WHERE id=%s RETURNING id",
                                     (hours, provider_id)).fetchone()
            if not row:
                raise LookupError('provider_not_found')
            self._insert_admin_audit(connection, admin_user_id=admin_user_id,
                action='provider.health_schedule_changed', provider_id=provider_id,
                request_id=request_id, details={'intervalHours': hours})
        return {'intervalHours': hours}

    def set_package_downloads(self, provider_id, package_id, enabled, reason, admin_user_id, request_id):
        if type(enabled) is not bool or not isinstance(package_id, str) or not package_id or len(package_id)>160:
            raise ValueError('invalid_package_download_control')
        if not isinstance(reason, str) or len(reason.strip())>500 or (not enabled and not reason.strip()):
            raise ValueError('download_control_reason_required')
        with self.connection() as connection:
            row = connection.execute("""UPDATE map_package SET downloads_disabled=%s,
                downloads_disabled_reason=%s, updated_at=now()
                WHERE id=%s AND provider_id=%s AND availability <> 'RETIRED'
                  AND EXISTS (SELECT 1 FROM map_provider p WHERE p.id=map_package.provider_id AND p.status <> 'RETIRED')
                RETURNING id""",
                (not enabled, reason.strip() if not enabled else None, package_id, provider_id)).fetchone()
            if not row:
                provider = connection.execute("SELECT status FROM map_provider WHERE id=%s", (provider_id,)).fetchone()
                raise LookupError('provider_retired' if provider and provider['status'] == 'RETIRED' else 'package_not_found')
            self._insert_admin_audit(connection, admin_user_id=admin_user_id,
                action='package.downloads_enabled' if enabled else 'package.downloads_disabled',
                provider_id=provider_id, target=package_id, reason=reason.strip(), request_id=request_id,
                details={'enabled': enabled})
        return {'packageId': package_id, 'enabled': enabled}

    def provider_download_urls(self, provider_id: str) -> list[dict[str, Any]]:
        from .provider_catalog import acquisition_withheld
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT DISTINCT ma.source_url, mp.source_updated_at,
                    mp.provider_region_id, mp.canonical_region_id, mp.country_codes, mp.country, mp.region, mp.availability
                FROM map_artifact ma
                JOIN map_package mp ON mp.id = ma.package_id
                WHERE mp.provider_id = %s
                  AND ma.required AND ma.kind = 'main'
                  AND mp.availability <> 'RETIRED'
                ORDER BY ma.source_url
                """,
                (provider_id,),
            ).fetchall()
        # Apply acquisition policy before sampling, so withheld first entries
        # neither trigger network access nor hide eligible download evidence.
        samples = []
        seen = set()
        for row in rows:
            codes = [*(row.get("country_codes") or []), *([row["country"]] if row.get("country") else [])]
            if acquisition_withheld(provider_id, row.get("provider_region_id"), codes,
                                    row.get("canonical_region_id") or row.get("region"), row.get("availability")):
                continue
            if row["source_url"] in seen:
                continue
            seen.add(row["source_url"])
            samples.append(row)
            if len(samples) == 8:
                break
        return samples

    def provider_runs(self, provider_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.connection() as connection:
            return list(connection.execute(
                """
                SELECT id, provider_id, started_at, finished_at, status,
                       package_count, artifact_count, error_code, error_detail,
                       latest_release, release_change_detected, new_package_count, updated_package_count
                FROM catalog_collection_run
                WHERE provider_id = %s
                ORDER BY started_at DESC, id DESC
                LIMIT %s
                """,
                (provider_id, limit),
            ).fetchall())

    def record_provider_health(
        self, result: ProviderHealthResult, *, audit: dict[str, Any] | None = None,
    ) -> int:
        values = result.as_database_values()
        with self.connection() as connection:
            row = connection.execute(
                """
                INSERT INTO provider_health_check (
                    provider_id, status, website_status, catalog_status,
                    redirect_status, download_status, mime_status, magic_status,
                    zip_status, img_status, last_update_status, http_status, final_url,
                    content_type, artifact_count, source_updated_at, error_code,
                    error_detail, duration_ms
                ) VALUES (
                    %(provider_id)s, %(status)s, %(website_status)s, %(catalog_status)s,
                    %(redirect_status)s, %(download_status)s, %(mime_status)s,
                    %(magic_status)s, %(zip_status)s, %(img_status)s, %(last_update_status)s,
                    %(http_status)s, %(final_url)s, %(content_type)s, %(artifact_count)s,
                    %(source_updated_at)s, %(error_code)s, %(error_detail)s, %(duration_ms)s
                ) RETURNING id
                """,
                values,
            ).fetchone()
            connection.execute(
                """
                UPDATE map_provider SET health_retry_not_before = CASE
                    WHEN %s::integer IS NOT NULL THEN GREATEST(health_retry_not_before,
                        now() + make_interval(secs => %s))
                    WHEN health_retry_not_before <= now() THEN NULL
                    ELSE health_retry_not_before END, updated_at = now()
                WHERE id = %s
                """,
                (values.get("retry_after_seconds"), values.get("retry_after_seconds"), values["provider_id"]),
            )
            if audit:
                self._insert_admin_audit(
                    connection, provider_id=values["provider_id"], target=str(row["id"]), **audit,
                )
        return int(row["id"])

    def set_provider_status(
        self,
        provider_id: str,
        status: str,
        *,
        admin_user_id: int,
        request_id: str | None = None,
        reason: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> bool:
        with self.connection() as connection:
            current = connection.execute(
                "SELECT status FROM map_provider WHERE id = %s FOR UPDATE",
                (provider_id,),
            ).fetchone()
            if current is None:
                return False
            old_status = str(current["status"] or "")
            row = connection.execute(
                """
                UPDATE map_provider SET status = %s, updated_at = now(),
                    first_activated_at = COALESCE(first_activated_at,
                        CASE WHEN %s = 'ACTIVE' THEN now() END)
                WHERE id = %s RETURNING id
                """,
                (status, status, provider_id),
            ).fetchone()
            if row is None:
                return False
            self._insert_admin_audit(
                connection,
                admin_user_id=admin_user_id,
                action="provider.status_changed",
                provider_id=provider_id,
                target=status,
                request_id=request_id,
                old_status=old_status,
                new_status=status,
                reason=reason or "No reason provided",
                details={
                    **(details or {}),
                    "oldStatus": old_status,
                    "newStatus": status,
                    "reason": reason or "No reason provided",
                },
            )
        return True

    def _insert_admin_audit(
        self,
        connection: Any,
        *,
        admin_user_id: int | None,
        action: str,
        provider_id: str | None = None,
        target: str | None = None,
        request_id: str | None = None,
        old_status: str | None = None,
        new_status: str | None = None,
        reason: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        connection.execute(
            """
            INSERT INTO admin_audit_log (
                admin_user_id, action, provider_id, old_status, new_status,
                reason, target, request_id, details
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            """,
            (
                admin_user_id, action, provider_id, old_status, new_status,
                reason, target, request_id,
                json.dumps(details or {}, ensure_ascii=False),
            ),
        )

    def audit_rows(self, provider_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.connection() as connection:
            return list(connection.execute(
                """
                SELECT id, admin_user_id, action, provider_id, old_status,
                       new_status, reason, target, request_id, details, occurred_at
                FROM admin_audit_log
                WHERE provider_id = %s
                ORDER BY occurred_at DESC, id DESC
                LIMIT %s
                """,
                (provider_id, limit),
            ).fetchall())

    def insert_map_event(self, event: dict[str, Any]) -> bool:
        with self.connection() as connection:
            map_package_id = None
            if event.get("mapId"):
                package = connection.execute(
                    "SELECT id FROM map_package WHERE id = %s",
                    (event["mapId"],),
                ).fetchone()
                map_package_id = package["id"] if package else None
            # Keep the exact reported map ID when the catalog does not know it
            # yet, so a later-published package can be attributed by identity.
            reported_map_id = event.get("mapId") if event.get("mapId") and map_package_id is None else None
            row = connection.execute(
                """
                INSERT INTO map_download_event (
                    event_id, operation_id, provider_id, map_package_id,
                    region, event_type, outcome, occurred_at, app_build,
                    release_label, is_local_test, acquisition_id, component_kind,
                    map_result_index, acquisition_purpose, reported_map_id, failure_reason
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                RETURNING event_id
                """,
                (
                    event["id"], event["operationId"], event["providerId"],
                    map_package_id, event.get("region"), event["eventType"],
                    event["outcome"], event["timestamp"], event.get("appBuild"),
                    event.get("releaseLabel"), is_local_release_label(event.get("releaseLabel")),
                    event.get("acquisitionId"), event.get("componentKind"),
                    event.get("mapResultIndex"), event.get("acquisitionPurpose"),
                    reported_map_id, event.get("failureReason"),
                ),
            ).fetchone()
        return row is not None

    # --- Support reports (contracts/SUPPORT_REPORT_CONTRACT.md) -------------
    # A separate, operator-only population: never statistics, never an input
    # to install, update, download, compatibility or funnel counts.

    def insert_support_report(self, report: dict[str, Any]) -> str:
        """Store one validated report: ``stored``, ``duplicate`` (same id) or ``conflict``.

        ``conflict`` means another report already owns the deterministic
        reference; the client must create a new report id.
        """
        with self.connection() as connection:
            row = connection.execute(
                """
                INSERT INTO support_report (
                    id, reference, created_at, app_build, release_label, is_local_test,
                    category, operation_id, user_message, report
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT DO NOTHING
                RETURNING id
                """,
                (
                    report["id"], report["reference"], report["createdAt"], report["appBuild"],
                    report["releaseLabel"], report["isLocalTest"], report["category"],
                    report.get("operationId"), report.get("userMessage"),
                    json.dumps(report["report"], ensure_ascii=False, sort_keys=True),
                ),
            ).fetchone()
            if row is not None:
                return "stored"
            existing = connection.execute(
                "SELECT id FROM support_report WHERE id = %s", (report["id"],),
            ).fetchone()
        return "duplicate" if existing else "conflict"

    def inventory_metrics_distribution(self, *, model_limit: int = 100) -> list[dict[str, Any]]:
        """Pre-write inventory timing per exact model and scope (non-local installation reports).

        Diagnostics only: never an input to install, update, download or
        compatibility counts.
        """
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT COALESCE(e.canonical_device_model_id, '') AS canonical_device_model_id,
                       e.compatibility_identity,
                       e.inventory_metrics->>'scope' AS scope,
                       count(*) AS report_count,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY (e.inventory_metrics->>'prewriteDurationMs')::bigint) AS duration_median,
                       percentile_cont(0.9) WITHIN GROUP (ORDER BY (e.inventory_metrics->>'prewriteDurationMs')::bigint) AS duration_p90,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY (e.inventory_metrics->>'prewriteObjectCount')::bigint) AS objects_median,
                       percentile_cont(0.9) WITHIN GROUP (ORDER BY (e.inventory_metrics->>'prewriteObjectCount')::bigint) AS objects_p90,
                       max(e.occurred_at) AS last_reported_at
                FROM compatibility_evidence_event AS e
                WHERE e.inventory_metrics IS NOT NULL AND e.is_local_test IS NOT TRUE
                GROUP BY 1, 2, 3
                ORDER BY report_count DESC, e.compatibility_identity, scope
                LIMIT %s
                """,
                (max(1, min(int(model_limit), 500)),),
            ).fetchall()
        def number(value: Any) -> float | None:
            return round(float(value), 1) if value is not None else None
        return [
            {
                "canonicalDeviceId": row["canonical_device_model_id"] or None,
                "compatibilityIdentity": row["compatibility_identity"],
                "scope": row["scope"],
                "reportCount": int(row["report_count"] or 0),
                "prewriteDurationMs": {"median": number(row["duration_median"]), "p90": number(row["duration_p90"])},
                "prewriteObjectCount": {"median": number(row["objects_median"]), "p90": number(row["objects_p90"])},
                "lastReportedAt": row["last_reported_at"].isoformat() if hasattr(row["last_reported_at"], "isoformat") else row["last_reported_at"],
            }
            for row in rows
        ]

    def open_failed_update_count(self) -> int:
        """Needs attention: open failed update reports from public builds. A
        planned report is a planned fix, and a report with a linked GitHub issue
        is counted as that issue."""
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT count(*) AS n FROM map_update_diagnostic
                WHERE outcome = 'FAILED' AND diagnostic_status = 'ACTIVE'
                  AND is_local_test IS FALSE AND linked_github_issue IS NULL
                  AND diagnostic_workflow_status <> 'PLANNED'
                """
            ).fetchone() or {}
        return int(row.get("n") or 0)

    def support_report_open_count(self) -> int:
        """Needs attention: open reports from public (non-local) builds."""
        with self.connection() as connection:
            row = connection.execute(
                "SELECT count(*) AS n FROM support_report WHERE status = 'OPEN' AND is_local_test IS FALSE"
            ).fetchone() or {}
        return int(row.get("n") or 0)

    def open_support_report_details(self, limit: int = 50) -> list[dict[str, Any]]:
        """Open public reports with their stored report body, newest receipt first."""
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT reference, received_at, created_at, app_build, release_label, category,
                       operation_id, linked_github_issue, user_message, report
                FROM support_report
                WHERE status = 'OPEN' AND is_local_test IS FALSE
                ORDER BY received_at DESC, id
                LIMIT %s
                """,
                (max(1, min(int(limit), 200)),),
            ).fetchall()
        details = [dict(row) for row in rows]
        for detail in details:
            if isinstance(detail.get("report"), str):
                detail["report"] = json.loads(detail["report"])
        return details

    def support_reports(
        self, *, status: str = "OPEN", limit: int = 50, offset: int = 0, local: bool = False,
    ) -> dict[str, Any]:
        """One page of reports (newest receipt first) plus totals independent of the page."""
        if status not in {"OPEN", "HANDLED", "ALL"}:
            raise ValueError("invalid_support_report_status")
        limit = max(1, min(int(limit), 200))
        offset = max(0, int(offset))
        local_clause = "is_local_test IS TRUE" if local else "is_local_test IS FALSE"
        with self.connection() as connection:
            counts = connection.execute(
                f"""
                SELECT count(*) FILTER (WHERE status = 'OPEN') AS open_count,
                       count(*) FILTER (WHERE status = 'HANDLED') AS handled_count,
                       count(*) AS total_count
                FROM support_report WHERE {local_clause}
                """
            ).fetchone() or {}
            rows = list(connection.execute(
                f"""
                SELECT id, reference, received_at, created_at, app_build, release_label,
                       is_local_test, category, operation_id, status, handled_at,
                       linked_github_issue,
                       report->>'title' AS title,
                       report->'device'->>'model' AS device_model,
                       report->'device'->>'variant' AS device_variant,
                       (user_message IS NOT NULL) AS has_user_message
                FROM support_report
                WHERE {local_clause} AND (%s = 'ALL' OR status = %s)
                ORDER BY received_at DESC, id
                LIMIT %s OFFSET %s
                """,
                (status, status, limit, offset),
            ).fetchall())
        open_count = int(counts.get("open_count") or 0)
        handled_count = int(counts.get("handled_count") or 0)
        return {
            "rows": [dict(row) for row in rows],
            "status": status,
            "limit": limit,
            "offset": offset,
            "openCount": open_count,
            "handledCount": handled_count,
            "totalCount": int(counts.get("total_count") or 0),
            "filteredTotal": {"OPEN": open_count, "HANDLED": handled_count}.get(status, open_count + handled_count),
        }

    def support_report_detail(self, reference: str) -> dict[str, Any] | None:
        """One report with its audit history and the diagnostics sharing its operation ID."""
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT r.*, u.username AS handled_by_username
                FROM support_report AS r
                LEFT JOIN admin_user AS u ON u.id = r.handled_by
                WHERE r.reference = %s
                """,
                (reference,),
            ).fetchone()
            if not row:
                return None
            detail = dict(row)
            if isinstance(detail.get("report"), str):
                detail["report"] = json.loads(detail["report"])
            detail["audit"] = [dict(item) for item in connection.execute(
                """
                SELECT a.action, a.previous_status, a.new_status, a.previous_github_issue,
                       a.new_github_issue, a.note, a.changed_at, u.username AS changed_by_username
                FROM support_report_audit AS a
                LEFT JOIN admin_user AS u ON u.id = a.changed_by
                WHERE a.support_report_id = %s
                ORDER BY a.id DESC
                LIMIT 50
                """,
                (detail["id"],),
            ).fetchall()]
            installations: list[dict[str, Any]] = []
            updates: list[dict[str, Any]] = []
            # Only public diagnostics are linked: local-test diagnostics are
            # not shown in the Admin diagnostic views.
            if detail.get("operation_id") and not detail.get("is_local_test"):
                installations = [dict(item) for item in connection.execute(
                    """
                    SELECT compatibility_identity, model, canonical_device_model_id,
                           count(*) AS result_count, max(occurred_at) AS last_occurred_at
                    FROM compatibility_evidence_event
                    WHERE operation_id = %s AND is_local_test IS NOT TRUE
                    GROUP BY compatibility_identity, model, canonical_device_model_id
                    ORDER BY last_occurred_at DESC
                    LIMIT 5
                    """,
                    (detail["operation_id"],),
                ).fetchall()]
                updates = [dict(item) for item in connection.execute(
                    """
                    SELECT event_id, outcome, provider, region, occurred_at
                    FROM map_update_diagnostic
                    WHERE operation_id = %s AND is_local_test IS FALSE
                    ORDER BY occurred_at DESC, event_id
                    LIMIT 5
                    """,
                    (detail["operation_id"],),
                ).fetchall()]
            detail["installationDiagnostics"] = installations
            detail["updateDiagnostics"] = updates
        return detail

    def review_support_report(
        self,
        reference: str,
        *,
        action: str,
        admin_user_id: int | None,
        note: str | None = None,
        linked_github_issue: str | None = None,
        request_id: str | None = None,
    ) -> bool:
        """Mark handled, reopen, or link/unlink a GitHub issue; audited, report content unchanged."""
        if action not in {"handle", "reopen", "issue"}:
            raise ValueError("invalid_support_report_action")
        if note is not None and (not note or len(note) > 2000):
            raise ValueError("invalid_support_report_note")
        with self.connection() as connection:
            row = connection.execute(
                "SELECT id, status, linked_github_issue, note FROM support_report WHERE reference = %s FOR UPDATE",
                (reference,),
            ).fetchone()
            if not row:
                return False
            previous_status = str(row["status"])
            previous_issue = row.get("linked_github_issue")
            new_status, new_issue, new_note = previous_status, previous_issue, row.get("note")
            if action == "handle":
                new_status = "HANDLED"
                new_note = note if note is not None else new_note
            elif action == "reopen":
                new_status = "OPEN"
                new_note = note if note is not None else new_note
            else:
                new_issue = linked_github_issue
            if (new_status, new_issue, new_note) == (previous_status, previous_issue, row.get("note")):
                return True
            connection.execute(
                """
                UPDATE support_report
                SET status = %s,
                    handled_at = CASE WHEN %s = 'HANDLED' THEN COALESCE(handled_at, now()) ELSE NULL END,
                    handled_by = CASE WHEN %s = 'HANDLED' THEN COALESCE(handled_by, %s) ELSE NULL END,
                    linked_github_issue = %s, note = %s, updated_at = now()
                WHERE id = %s
                """,
                (new_status, new_status, new_status, admin_user_id, new_issue, new_note, row["id"]),
            )
            audit_action = {
                "handle": "HANDLED", "reopen": "REOPENED",
                "issue": "ISSUE_LINKED" if new_issue else "ISSUE_UNLINKED",
            }[action]
            connection.execute(
                """
                INSERT INTO support_report_audit (
                    support_report_id, action, previous_status, new_status,
                    previous_github_issue, new_github_issue, note, changed_by
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (row["id"], audit_action, previous_status, new_status, previous_issue, new_issue,
                 note, admin_user_id),
            )
            self._insert_admin_audit(
                connection,
                admin_user_id=admin_user_id,
                action="support_report." + audit_action.lower(),
                target=f"support-report:{reference}",
                request_id=request_id,
                old_status=previous_status,
                new_status=new_status,
                reason=note,
                details={"reference": reference, "previousIssue": previous_issue, "issue": new_issue},
            )
        return True

    def insert_app_funnel_event(self, event: dict[str, Any]) -> bool:
        """Store one validated funnel event; a replayed event ID is a no-op."""
        with self.connection() as connection:
            row = connection.execute(
                """
                INSERT INTO app_funnel_event (
                    event_id, session_id, occurred_at, app_build, release_label,
                    is_local_test, stage, outcome, base_model, dropped_package_count,
                    conflicting_apps, holder_kind, usb_product_id, usb_interface_class,
                    catalog_failure_reason
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                ON CONFLICT (event_id) DO NOTHING
                RETURNING event_id
                """,
                (
                    event["id"], event["sessionId"], event["occurredAt"], event["appBuild"],
                    event["releaseLabel"], event["isLocalTest"], event["stage"], event["outcome"],
                    event.get("baseModel"), event.get("droppedPackageCount"),
                    None if event.get("conflictingApps") is None else json.dumps(event["conflictingApps"]),
                    event.get("holderKind"), event.get("usbProductId"), event.get("usbInterfaceClass"),
                    event.get("catalogFailureReason"),
                ),
            ).fetchone()
        return row is not None

    def insert_web_installer_row(self, table: str, row: dict[str, Any]) -> bool:
        """Store one validated web installer event or relay job; a replayed ID is a no-op."""
        key = {"web_installer_event": "event_id", "web_installer_relay_job": "job_id"}[table]
        columns = ", ".join(row)
        with self.connection() as connection:
            inserted = connection.execute(
                f"INSERT INTO {table} ({columns}) VALUES ({', '.join(['%s'] * len(row))}) "
                f"ON CONFLICT ({key}) DO NOTHING RETURNING {key}",
                tuple(row.values()),
            ).fetchone()
        return inserted is not None

    def web_installer_rows(
        self, since: datetime | None, until: datetime | None = None,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        """Period events and relay jobs without test records (newest first), and
        the count and last receipt of test records for the delivery check.

        shortcut: whole period rows are summarized in Python; at beta web
        traffic this is small. Move the counts to SQL GROUP BY when it grows."""
        event_where, event_values = _web_installer_period("occurred_at", since, until)
        job_where, job_values = _web_installer_period("requested_at", since, until)
        with self.connection() as connection:
            events = list(connection.execute(
                # device_name, for failures before the watch reported its model
                # text: the resolved catalog model, else the one model a reviewed
                # USB mapping names (display only; identity rules still need the
                # model text, so nothing is counted for that model).
                f"SELECT e.*, COALESCE(d.canonical_model, u.name) AS device_name FROM web_installer_event e"
                f" LEFT JOIN device_model d ON d.id = e.canonical_device_model_id"
                f" LEFT JOIN LATERAL (SELECT min(dm.canonical_model) AS name FROM device_identity_mapping m"
                f" JOIN device_model dm ON dm.id = m.device_model_id"
                f" WHERE m.kind = 'USB' AND m.status <> 'REJECTED' AND e.usb_product_id IS NOT NULL"
                f" AND m.value = lpad(to_hex(e.usb_vendor_id), 4, '0') || ':' || lpad(to_hex(e.usb_product_id), 4, '0')"
                f" HAVING count(DISTINCT m.device_model_id) = 1 AND bool_and(m.status = 'APPROVED')) u ON true"
                f" WHERE {event_where} ORDER BY occurred_at DESC", event_values,
            ).fetchall())
            jobs = list(connection.execute(
                f"SELECT * FROM web_installer_relay_job WHERE {job_where} ORDER BY requested_at DESC", job_values,
            ).fetchall())
            tests = connection.execute(
                """
                SELECT count(*) AS count, max(received_at) AS last FROM (
                    SELECT received_at FROM web_installer_event WHERE is_test
                    UNION ALL SELECT received_at FROM web_installer_relay_job WHERE is_test
                ) AS t
                """
            ).fetchone() or {}
        text_ids = lambda row: {**row, **{k: str(row[k]) for k in ("event_id", "session_id") if row.get(k) is not None}}
        return [text_ids(dict(r)) for r in events], [dict(r) for r in jobs], {
            "count": int(tests.get("count") or 0), "last": tests.get("last"),
        }

    def web_installer_first_at(self) -> datetime | None:
        """Earliest non-test web installer record, for the ``all`` trend grid."""
        with self.connection() as connection:
            row = connection.execute(
                """
                SELECT least(
                    (SELECT min(occurred_at) FROM web_installer_event WHERE is_test IS NOT TRUE),
                    (SELECT min(requested_at) FROM web_installer_relay_job WHERE is_test IS NOT TRUE)
                ) AS first_at
                """
            ).fetchone()
        return row["first_at"] if row else None

    def web_installer_trend(
        self, since: datetime | None, until: datetime | None, *, bucket: str, time_zone: str = "UTC",
    ) -> list[dict[str, Any]]:
        """Dashboard Web view counts per bucket, in the app trend field names:
        counted map results by occurredAt and finished relay jobs by requestedAt."""
        local = {"hour": "hour", "day": "day", "week": "week", "month": "month"}.get(bucket)
        if local is None:
            raise ValueError("invalid web installer trend bucket")
        bucket_sql = ("at - (local_at - date_trunc('hour', local_at))" if bucket == "hour"
                      else f"(date_trunc('{local}', local_at) AT TIME ZONE %s)")
        event_where, event_values = _web_installer_period("occurred_at", since, until)
        job_where, job_values = _web_installer_period("requested_at", since, until)
        with self.connection() as connection:
            rows = connection.execute(
                f"""
                WITH counted AS (
                    SELECT occurred_at AS at, CASE
                        WHEN result = 'SUCCEEDED' AND operation = 'update' THEN 'map_update_success_count'
                        WHEN result = 'SUCCEEDED' THEN 'success_count'
                        WHEN operation = 'update' THEN 'map_update_failed_count'
                        ELSE 'failed_count' END AS field
                    FROM web_installer_map_result
                    WHERE {event_where}
                    UNION ALL
                    SELECT requested_at, CASE WHEN outcome = 'DELIVERED' THEN 'download_success_count'
                        ELSE 'download_failed_count' END
                    FROM web_installer_relay_job
                    WHERE outcome IN ('DELIVERED', 'FAILED', 'REFUSED', 'INTERRUPTED') AND {job_where}
                ), localized AS (
                    SELECT field, at, timezone(%s, at) AS local_at FROM counted WHERE field IS NOT NULL
                )
                SELECT {bucket_sql} AS bucket, field, count(*) AS count
                FROM localized GROUP BY 1, 2
                """,
                [*event_values, *job_values, time_zone, *([] if bucket == "hour" else [time_zone])],
            ).fetchall()
        return [dict(row) for row in rows]

    def web_installer_identity_review(self) -> list[dict[str, Any]]:
        """Counted web installs with no catalog model, newest first, each with
        the current identity assessment of its model text and USB code (the
        rows of the Identity review web items). Every row, like the app queue,
        so the page agrees with the Needs attention count."""
        with self.connection() as connection:
            rows = list(connection.execute(
                f"""
                SELECT e.event_id, e.occurred_at, w.result, e.provider AS provider_id, p.name AS provider_name,
                       e.package_id AS map_package_id, mp.name AS map_package_name, mp.region,
                       COALESCE(mp.geographic_region_id, mp.canonical_region_id) AS canonical_region_id,
                       mp.country AS region_country, e.failure_stage, e.reason,
                       e.model, e.usb_vendor_id, e.usb_product_id, e.canonical_device_model_id
                FROM web_installer_map_result AS w
                JOIN web_installer_event AS e USING (event_id)
                LEFT JOIN map_package AS mp ON mp.id = e.package_id
                LEFT JOIN map_provider AS p ON p.id = e.provider
                WHERE w.canonical_device_model_id IS NULL AND w.operation = 'install'
                ORDER BY e.occurred_at DESC
                """
            ).fetchall())
            if not rows:
                return []
            devices = list(connection.execute(IDENTITY_DEVICE_QUERY).fetchall())
            mappings = list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall())
        result = []
        for row in rows:
            item = {**dict(row), "event_id": str(row["event_id"])}
            item["usb_code"] = (f"{row['usb_vendor_id']:04x}:{row['usb_product_id']:04x}"
                                if row["usb_vendor_id"] is not None and row["usb_product_id"] is not None else None)
            item["current_identity_assessment"] = assess_identity(web_installer_identity_event(row), devices, mappings)
            result.append(item)
        return result

    def resolve_web_installer_identity(
        self,
        event_id: str,
        *,
        action: str,
        canonical_device_model_id: str | None,
        admin_user_id: int | None,
        reason: str | None = None,
        note: str | None = None,
    ) -> int:
        """Apply an administrator identity decision to one counted web result,
        with the app rules: no action may contradict a reviewed USB code link,
        ``ASSIGN`` refuses a model that conflicts with the reported model text,
        ``MANUAL_ASSIGN`` confirms it explicitly with a written reason,
        ``LEAVE_UNRESOLVED`` removes the model again. Every
        decision is audited; a repeat of the latest decision writes nothing."""
        normalized_action = action.strip().upper()
        if normalized_action not in {"ASSIGN", "MANUAL_ASSIGN", "LEAVE_UNRESOLVED"}:
            raise IdentityResolutionError("unsupported_identity_action", "This identity action is not available.")
        if normalized_action == "LEAVE_UNRESOLVED":
            canonical_device_model_id = None
        else:
            canonical_device_model_id = (canonical_device_model_id or "").strip()
            if not canonical_device_model_id:
                raise IdentityResolutionError("missing_model_selection", "Choose a specific catalog model before confirming.")
        try:
            event_id = str(UUID(event_id.strip()))
        except ValueError:
            return 0
        with self.connection() as connection:
            # The counted population of web_installer_map_result, locked.
            row = connection.execute(
                """
                SELECT * FROM web_installer_event
                WHERE event_id = %s::uuid AND stage = 'MAP_RESULT' AND is_test IS NOT TRUE
                  AND (outcome = 'SUCCEEDED' OR (outcome = 'FAILED' AND write_started IS TRUE))
                FOR UPDATE
                """, (event_id,),
            ).fetchone()
            if row is None:
                return 0
            if canonical_device_model_id is not None:
                device = connection.execute(
                    """
                    SELECT id, model, variant, case_size_mm, screen_technology, solar, inreach
                    FROM device_model WHERE id = %s AND manufacturer = 'Garmin'
                    """, (canonical_device_model_id,),
                ).fetchone()
                if device is None:
                    raise IdentityResolutionError("canonical_device_not_found", "That catalog model is no longer available.")
                mappings = list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall())
                conflicts = selected_identity_conflicts(web_installer_identity_event(row), device, mappings)
                hard_conflicts = hard_identity_conflicts(conflicts)
                if hard_conflicts or (conflicts and (normalized_action == "ASSIGN" or not note)):
                    devices = list(connection.execute("SELECT * FROM device_model").fetchall())
                    self._raise_identity_conflicts(
                        normalized_action,
                        self._identity_conflict_details(row, device, hard_conflicts, devices),
                        self._identity_conflict_details(row, device, conflicts, devices),
                    )
            target_resolution = "UNRESOLVED" if canonical_device_model_id is None else "MANUAL"
            latest = connection.execute(
                "SELECT action, new_canonical_device_model_id FROM web_installer_identity_audit "
                "WHERE event_id = %s::uuid ORDER BY id DESC LIMIT 1", (event_id,),
            ).fetchone()
            if (latest and latest["action"] == normalized_action
                    and latest["new_canonical_device_model_id"] == canonical_device_model_id
                    and row.get("canonical_device_model_id") == canonical_device_model_id
                    and row.get("identity_resolution") == target_resolution):
                return 1
            generated_reason = {
                "ASSIGN": "Administrator selected a catalog model for this web result.",
                "MANUAL_ASSIGN": "Administrator manually confirmed a catalog model despite a reported conflict.",
                "LEAVE_UNRESOLVED": "Administrator removed the catalog model of this web result.",
            }[normalized_action]
            connection.execute(
                "UPDATE web_installer_event SET canonical_device_model_id = %s, identity_resolution = %s "
                "WHERE event_id = %s::uuid", (canonical_device_model_id, target_resolution, event_id),
            )
            connection.execute(
                """
                INSERT INTO web_installer_identity_audit (
                    event_id, previous_canonical_device_model_id, previous_resolution,
                    new_canonical_device_model_id, action, reason, note, corrected_by
                ) VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s)
                """,
                (event_id, row.get("canonical_device_model_id"), row.get("identity_resolution"),
                 canonical_device_model_id, normalized_action,
                 (reason or "").strip() or generated_reason, (note or "").strip() or None, admin_user_id),
            )
            return 1

    def resolve_web_installer_identities(self, *, limit: int = 5000) -> dict[str, int]:
        """Resolve the catalog model of web connections and map results that
        have none yet, with the same identity assessment as app reports. The
        scheduler runs it at start and after each cycle, so rows received
        before a catalog or USB mapping change resolve later. Automatic
        resolutions (exact, single match, learned USB code) are checked again
        under the current rules: a row whose model the rules no longer give,
        such as a learned code that now names several models, loses or
        changes it. Every eligible row is checked on each call, ``limit``
        rows per transaction in event id order; a row locked by a concurrent
        write waits for the next call. A row with any administrator decision
        (Identity review) keeps that decision."""
        summary = {"pending": 0, "resolved": 0, "rechecked": 0, "changed": 0}
        after = None
        while True:
            with self.connection() as connection:
                rows = list(connection.execute(
                    f"""
                    SELECT event_id, model, usb_vendor_id, usb_product_id,
                           canonical_device_model_id, identity_resolution
                    FROM web_installer_event
                    WHERE (canonical_device_model_id IS NULL
                           OR identity_resolution IN ('EXACT', 'SINGLE_MATCH', 'USB_LEARNED'))
                      AND NOT EXISTS (SELECT 1 FROM web_installer_identity_audit a WHERE a.event_id = web_installer_event.event_id)
                      AND is_test IS NOT TRUE
                      AND stage IN ('CONNECT', 'MAP_RESULT')
                      AND (model IS NOT NULL OR usb_product_id IS NOT NULL)
                      {"AND event_id > %s" if after is not None else ""}
                    ORDER BY event_id LIMIT %s FOR UPDATE SKIP LOCKED
                    """, (*(() if after is None else (after,)), limit),
                ).fetchall())
                if not rows:
                    return summary
                after = rows[-1]["event_id"]
                devices = list(connection.execute(IDENTITY_DEVICE_QUERY).fetchall())
                mappings = list(connection.execute(IDENTITY_MAPPING_QUERY).fetchall())
                usb_models = usb_code_models(mappings, list(connection.execute(LEARNED_USB_QUERY).fetchall()))
                for row in rows:
                    unresolved = row["canonical_device_model_id"] is None
                    summary["pending" if unresolved else "rechecked"] += 1
                    device_id, resolution = web_installer_identity(row, devices, mappings, usb_models)
                    if (device_id, resolution) == (row["canonical_device_model_id"], row["identity_resolution"]):
                        continue
                    connection.execute(
                        "UPDATE web_installer_event SET canonical_device_model_id = %s, identity_resolution = %s "
                        "WHERE event_id = %s", (device_id, resolution, row["event_id"]),
                    )
                    if unresolved:
                        summary["resolved"] += device_id is not None
                    else:
                        summary["changed"] += 1
            if len(rows) < limit:
                return summary

    @staticmethod
    def _web_installer_map_filter(filters: dict[str, Any], alias: str, time_column: str) -> tuple[str, list[Any]]:
        """Map statistics population filters applied to web records."""
        clauses, values = [f"{alias}.is_test IS NOT TRUE"], []
        for key, clause in (("provider", f"{alias}.provider = %s"), ("map", f"{alias}.package_id = %s"),
                            ("region", "upper(mp.region) = %s"),
                            ("dateFrom", f"{alias}.{time_column} >= %s"), ("dateTo", f"{alias}.{time_column} <= %s")):
            if filters.get(key):
                clauses.append(clause)
                values.append(filters[key])
        return " AND ".join(clauses), values

    def web_installer_map_statistics(
        self, filters: dict[str, Any], *, trend_bucket: str | None = None, time_zone: str = "UTC",
    ) -> list[dict[str, Any]]:
        """Web records in the map statistics row shape, so the Maps page and
        the Dashboard sum them with app rows: counted map results as main-map
        installs and updates, finished relay jobs as downloads (the Dashboard
        Web rule). With ``trend_bucket``: per-bucket counts in the trend field
        names instead."""
        result_where, result_values = self._web_installer_map_filter(filters, "w", "occurred_at")
        job_where, job_values = self._web_installer_map_filter(filters, "j", "requested_at")
        package = """mp.name AS map_package_name, mp.map_type, mp.region,
                   COALESCE(mp.geographic_region_id, mp.canonical_region_id) AS canonical_region_id,
                   mp.country AS region_country, 'main'::text AS component_kind, NULL::text AS acquisition_purpose"""
        source = f"""
            SELECT w.occurred_at, w.provider AS provider_id, p.name AS provider_name,
                   w.package_id AS map_package_id, {package},
                   CASE WHEN w.operation = 'update' THEN
                            CASE WHEN w.result = 'SUCCEEDED' THEN 'MAP_UPDATE_SUCCEEDED' ELSE 'MAP_UPDATE_FAILED' END
                        ELSE CASE WHEN w.result = 'SUCCEEDED' THEN 'INSTALL_SUCCEEDED' ELSE 'INSTALL_FAILED' END
                   END AS event_type, w.result AS outcome
            FROM web_installer_map_result AS w
            LEFT JOIN map_package AS mp ON mp.id = w.package_id
            LEFT JOIN map_provider AS p ON p.id = w.provider
            WHERE {result_where}
            UNION ALL
            SELECT j.requested_at, j.provider, p.name, j.package_id, {package},
                   CASE WHEN j.outcome = 'DELIVERED' THEN 'DOWNLOAD_SUCCEEDED' ELSE 'DOWNLOAD_FAILED' END,
                   CASE WHEN j.outcome = 'DELIVERED' THEN 'SUCCEEDED' ELSE 'FAILED' END
            FROM web_installer_relay_job AS j
            LEFT JOIN map_package AS mp ON mp.id = j.package_id
            LEFT JOIN map_provider AS p ON p.id = j.provider
            WHERE j.outcome IN ('DELIVERED', 'FAILED', 'REFUSED', 'INTERRUPTED') AND {job_where}
        """
        values: list[Any] = [*result_values, *job_values]
        if trend_bucket is not None:
            local = {"hour": "hour", "day": "day", "week": "week", "month": "month"}[trend_bucket]
            bucket_sql = ("occurred_at - (local_at - date_trunc('hour', local_at))" if trend_bucket == "hour"
                          else f"(date_trunc('{local}', local_at) AT TIME ZONE %s)")
            query = f"""
                WITH web_rows AS ({source}),
                localized AS (SELECT web_rows.*, timezone(%s, occurred_at) AS local_at FROM web_rows)
                SELECT {bucket_sql} AS bucket,
                       count(*) FILTER (WHERE event_type = 'INSTALL_SUCCEEDED') AS success_count,
                       count(*) FILTER (WHERE event_type = 'INSTALL_FAILED') AS failed_count,
                       count(*) FILTER (WHERE event_type = 'DOWNLOAD_SUCCEEDED') AS download_success_count,
                       count(*) FILTER (WHERE event_type = 'DOWNLOAD_FAILED') AS download_failed_count,
                       count(*) FILTER (WHERE event_type IN ('MAP_UPDATE_SUCCEEDED', 'MAP_UPDATE_FAILED')) AS map_update_count,
                       count(*) FILTER (WHERE event_type = 'MAP_UPDATE_SUCCEEDED') AS map_update_success_count,
                       count(*) FILTER (WHERE event_type = 'MAP_UPDATE_FAILED') AS map_update_failed_count
                FROM localized GROUP BY 1 ORDER BY 1
            """
            values += [time_zone, *([] if trend_bucket == "hour" else [time_zone])]
        else:
            query = f"""
                SELECT provider_id, provider_name, map_package_id, map_package_name, map_type, region,
                       canonical_region_id, region_country, component_kind, acquisition_purpose, event_type, outcome,
                       count(*) AS event_count, count(*) AS operation_count,
                       min(occurred_at) AS first_occurred_at, max(occurred_at) AS last_occurred_at,
                       min(occurred_at) AS first_event_at, max(occurred_at) AS last_event_at,
                       'web'::text AS source
                FROM ({source}) AS web_rows
                GROUP BY provider_id, provider_name, map_package_id, map_package_name, map_type, region,
                         canonical_region_id, region_country, component_kind, acquisition_purpose, event_type, outcome
                ORDER BY last_occurred_at DESC
            """
        with self.connection() as connection:
            _skip_jit_compilation(connection)
            return [dict(row) for row in connection.execute(query, values).fetchall()]

    def web_installer_recent_results(
        self, since: datetime | None, until: datetime | None = None, *, limit: int = 20,
    ) -> list[dict[str, Any]]:
        """Newest counted web results in the Dashboard Activity row shape."""
        where, values = _web_installer_period("w.occurred_at", since, until)
        where = where.replace("is_test", "w.is_test")
        with self.connection() as connection:
            rows = connection.execute(
                f"""
                SELECT w.event_id, w.occurred_at, w.provider AS provider_id, p.name AS provider_name,
                       w.package_id AS map_package_id, COALESCE(mp.name, w.package_id) AS map_package_name,
                       COALESCE(mp.name, mp.region, w.package_id) AS display_name, mp.region,
                       mp.country AS region_country, 'main'::text AS component_kind,
                       w.canonical_device_model_id, dm.model, dm.variant, w.model AS reported_model,
                       CASE WHEN w.operation = 'update' THEN
                                CASE WHEN w.result = 'SUCCEEDED' THEN 'MAP_UPDATE_SUCCEEDED' ELSE 'MAP_UPDATE_FAILED' END
                            ELSE CASE WHEN w.result = 'SUCCEEDED' THEN 'INSTALL_SUCCEEDED' ELSE 'INSTALL_FAILED' END
                       END AS event_type, w.result AS outcome, 'web'::text AS source
                FROM web_installer_map_result AS w
                LEFT JOIN map_package AS mp ON mp.id = w.package_id
                LEFT JOIN map_provider AS p ON p.id = w.provider
                LEFT JOIN device_model AS dm ON dm.id = w.canonical_device_model_id
                WHERE {where}
                ORDER BY w.occurred_at DESC LIMIT %s
                """, [*values, limit],
            ).fetchall()
        return [dict(row) for row in rows]

    def app_installs_without_model_report(self, *, distribution: str | None = None) -> dict[str, Any]:
        """All-time app map installs that Maps counts but no watch report
        backs: a counted INSTALL_SUCCEEDED map event (the Maps rule) with no
        compatibility report for its operation, provider, map result and
        region. Installations shows them as one row, so its App total equals
        the Maps App installs (``distribution`` ``app`` or ``appstore``: that
        part of them, as on Maps)."""
        effective = _effective_occurred_at_sql("e")
        distribution_sql = "".join(
            f"AND {clause} " for clause in _distribution_clauses({"distribution": distribution}, "installed"))
        with self.connection() as connection:
            _prefer_hash_joins(connection)
            row = connection.execute(
                f"""
                WITH identified AS (
                    SELECT e.*, {effective} AS effective_occurred_at,
                           CASE WHEN e.map_result_index IS NOT NULL
                                THEN 'install:' || e.operation_id::text || ':' || e.map_result_index::text
                                ELSE 'event:' || e.event_id::text END AS logical_key
                    FROM map_download_event AS e
                    WHERE e.is_local_test IS NOT TRUE AND e.statistics_exclusion_code IS NULL
                      AND e.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')
                ), flags AS (
                    SELECT logical_key,
                           count(DISTINCT (provider_id, COALESCE(map_package_id, reported_map_id), region, component_kind,
                                           acquisition_purpose, event_type, outcome)) > 1 AS conflict
                    FROM identified GROUP BY logical_key
                ), ranked AS (
                    SELECT i.*, f.conflict,
                           row_number() OVER (PARTITION BY i.logical_key ORDER BY i.effective_occurred_at, i.event_id) AS rank
                    FROM identified AS i JOIN flags AS f USING (logical_key)
                )
                SELECT count(*) AS successful_install_count, max(installed.effective_occurred_at) AS last_success
                FROM ranked AS installed
                LEFT JOIN map_package AS installed_package
                  ON installed_package.id = COALESCE(installed.map_package_id, installed.reported_map_id)
                WHERE installed.rank = 1 AND NOT installed.conflict
                  AND installed.event_type = 'INSTALL_SUCCEEDED' AND installed.outcome = 'SUCCEEDED'
                  AND installed.component_kind IS DISTINCT FROM 'contours'
                  {distribution_sql}
                  AND NOT EXISTS (
                      SELECT 1 FROM compatibility_evidence_event AS evidence
                      WHERE evidence.is_local_test IS NOT TRUE AND evidence.statistics_exclusion_code IS NULL
                        AND evidence.operation_id = installed.operation_id
                        AND evidence.provider = installed.provider_id
                        AND (installed.map_result_index IS NULL OR evidence.map_result_index = installed.map_result_index)
                        AND (
                            installed.region IS NOT DISTINCT FROM evidence.region
                            OR (
                                installed_package.provider_id = installed.provider_id
                                AND evidence.region IN (installed_package.provider_region_id,
                                                        installed_package.canonical_region_id, installed_package.region)
                                AND installed.region IN (installed_package.provider_region_id,
                                                         installed_package.canonical_region_id, installed_package.region)
                            )
                        )
                  )
                """
            ).fetchone() or {}
        return {"successful_install_count": int(row.get("successful_install_count") or 0),
                "last_success": row.get("last_success")}

    def web_installer_installation_rows(self) -> list[dict[str, Any]]:
        """All-time counted web installs in the Installations row shape: one
        row per catalog model, and one per reported watch text while the watch
        matches no single model (counted in totals, never for a model)."""
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT canonical_device_model_id,
                       CASE WHEN canonical_device_model_id IS NULL THEN COALESCE(NULLIF(trim(model), ''), 'Unknown') END
                           AS reported_model,
                       count(*) AS attempted_install_count,
                       count(*) FILTER (WHERE result = 'SUCCEEDED') AS successful_install_count,
                       count(*) FILTER (WHERE result = 'FAILED') AS failed_install_count,
                       max(occurred_at) FILTER (WHERE result = 'SUCCEEDED') AS last_success,
                       max(occurred_at) FILTER (WHERE result = 'FAILED') AS last_failure,
                       max(occurred_at) AS last_evidence
                FROM web_installer_map_result
                WHERE operation = 'install'
                GROUP BY 1, 2
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def web_installer_device_results(self, device_id: str) -> list[dict[str, Any]]:
        """Counted web install results of one catalog model, newest first: the
        web rows of the model page Installation history (same population as
        its Web install counts)."""
        with self.connection() as connection:
            rows = connection.execute(
                """
                SELECT w.event_id, w.occurred_at, w.result, w.provider AS provider_id, p.name AS provider_name,
                       w.package_id AS map_package_id, mp.name AS map_package_name, mp.region,
                       COALESCE(mp.geographic_region_id, mp.canonical_region_id) AS canonical_region_id,
                       mp.country AS region_country, e.failure_stage, e.reason, e.identity_resolution
                FROM web_installer_map_result AS w
                JOIN web_installer_event AS e USING (event_id)
                LEFT JOIN map_package AS mp ON mp.id = w.package_id
                LEFT JOIN map_provider AS p ON p.id = w.provider
                WHERE w.canonical_device_model_id = %s AND w.operation = 'install'
                ORDER BY w.occurred_at DESC
                """, (device_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def app_funnel_summary(
        self, since: datetime | None, until: datetime | None = None, *, model_limit: int = 10,
        trend_bucket: str | None = None, time_zone: str = "UTC", by_version: bool = False,
        measurements: bool = False,
    ) -> dict[str, Any]:
        """Distinct-session funnel counts for a period (local test builds excluded).

        A separate population: it never enters install, update, download or
        compatibility counts. Period membership uses the same receipt-time rule
        for far-future client clocks as the map-statistics read model.
        ``trend_bucket`` (hour, day, week or month in ``time_zone``) adds the
        period's sessions per bucket of each session's first event.
        ``by_version`` adds the same session counts per app version (the
        release label without build metadata). ``measurements`` adds, per
        measurement field, the sessions that reported it and the sessions per
        reported value.
        """
        effective = _effective_occurred_at_sql("e")
        clauses = ["e.is_local_test IS NOT TRUE"]
        values: list[Any] = []
        if since is not None:
            clauses.append(f"{effective} >= %s")
            values.append(since)
        if until is not None:
            clauses.append(f"{effective} <= %s")
            values.append(until)
        where = " AND ".join(clauses)
        # One row per period session. A session that never reported
        # DEVICE_CONNECT=CONNECTED in the period counts as never connected;
        # Install allowed needs CONNECTED and AUTHORIZATION=APPROVED.
        # A session is one app launch, so it has one release label; the lowest
        # label decides if a session ever carried two.
        sessions_sql = f"""
            SELECT e.session_id,
                   min({effective}) AS first_at,
                   min(split_part(e.release_label, '+', 1)) AS version,
                   bool_or(e.stage = 'DEVICE_CONNECT' AND e.outcome = 'CONNECTED') AS connected,
                   bool_or(e.stage = 'AUTHORIZATION' AND e.outcome = 'APPROVED') AS approved,
                   bool_or(e.stage = 'DEVICE_CONNECT') AS connect_signal
            FROM app_funnel_event AS e
            WHERE {where}
            GROUP BY e.session_id
        """
        with self.connection() as connection:
            totals = connection.execute(
                f"""
                SELECT count(*) AS session_count,
                       count(*) FILTER (WHERE NOT s.connected) AS never_connected_count,
                       count(*) FILTER (WHERE s.connected AND s.approved) AS approved_count,
                       count(*) FILTER (WHERE NOT s.connected AND NOT s.connect_signal) AS no_signal_count
                FROM ({sessions_sql}) AS s
                """,
                values,
            ).fetchone() or {}
            stages = list(connection.execute(
                f"""
                SELECT e.stage, e.outcome, count(DISTINCT e.session_id) AS session_count
                FROM app_funnel_event AS e
                WHERE {where}
                GROUP BY e.stage, e.outcome
                """,
                values,
            ).fetchall())
            # Connection signals of the sessions that never connected only, so
            # these rows explain the Never connected number.
            never_connected = list(connection.execute(
                f"""
                SELECT e.outcome, count(DISTINCT e.session_id) AS session_count
                FROM app_funnel_event AS e
                JOIN ({sessions_sql}) AS s ON s.session_id = e.session_id AND NOT s.connected
                WHERE {where} AND e.stage = 'DEVICE_CONNECT'
                GROUP BY e.outcome
                """,
                values + values,
            ).fetchall())
            # The top ``model_limit`` base models by distinct sessions, each
            # with all of its waiting outcomes.
            models = list(connection.execute(
                f"""
                WITH waiting AS (
                    SELECT e.base_model, e.outcome, e.session_id
                    FROM app_funnel_event AS e
                    WHERE {where}
                      AND e.stage = 'AUTHORIZATION'
                      AND e.outcome IN ('PENDING', 'UNKNOWN_MODEL', 'AMBIGUOUS')
                      AND e.base_model IS NOT NULL
                ), top_models AS (
                    SELECT base_model FROM waiting GROUP BY base_model
                    ORDER BY count(DISTINCT session_id) DESC, base_model
                    LIMIT %s
                )
                SELECT w.base_model, w.outcome, count(DISTINCT w.session_id) AS session_count
                FROM waiting AS w JOIN top_models USING (base_model)
                GROUP BY w.base_model, w.outcome
                ORDER BY session_count DESC, w.base_model, w.outcome
                """,
                values + [model_limit],
            ).fetchall())
            version_rows: list[dict[str, Any]] = []
            version_outcomes: list[dict[str, Any]] = []
            if by_version:
                version_rows = list(connection.execute(
                    f"""
                    SELECT s.version, count(*) AS session_count,
                           count(*) FILTER (WHERE s.connected) AS connected_count,
                           count(*) FILTER (WHERE s.connected AND s.approved) AS approved_count,
                           count(*) FILTER (WHERE NOT s.connected) AS never_connected_count,
                           count(*) FILTER (WHERE NOT s.connected AND NOT s.connect_signal) AS no_signal_count
                    FROM ({sessions_sql}) AS s
                    GROUP BY s.version
                    """,
                    values,
                ).fetchall())
                version_outcomes = list(connection.execute(
                    f"""
                    SELECT s.version, e.outcome, count(DISTINCT e.session_id) AS session_count
                    FROM app_funnel_event AS e
                    JOIN ({sessions_sql}) AS s ON s.session_id = e.session_id AND NOT s.connected
                    WHERE {where} AND e.stage = 'DEVICE_CONNECT'
                    GROUP BY s.version, e.outcome
                    """,
                    values + values,
                ).fetchall())
            measurement_totals: dict[str, Any] = {}
            measurement_values: list[dict[str, Any]] = []
            if measurements:
                measurement_totals = connection.execute(
                    f"""
                    SELECT count(DISTINCT e.session_id) FILTER (WHERE e.conflicting_apps IS NOT NULL) AS conflicting_apps,
                           count(DISTINCT e.session_id) FILTER (WHERE e.conflicting_apps = '[]'::jsonb) AS conflicting_apps_empty,
                           count(DISTINCT e.session_id) FILTER (WHERE e.holder_kind IS NOT NULL) AS holder_kind,
                           count(DISTINCT e.session_id) FILTER (WHERE e.usb_product_id IS NOT NULL) AS usb_product_id,
                           count(DISTINCT e.session_id) FILTER (WHERE e.usb_interface_class IS NOT NULL) AS usb_interface_class,
                           count(DISTINCT e.session_id) FILTER (WHERE e.catalog_failure_reason IS NOT NULL) AS catalog_failure_reason
                    FROM app_funnel_event AS e
                    WHERE {where}
                    """,
                    values,
                ).fetchone() or {}
                # One row per field and reported value; a session with several
                # conflicting apps counts once under each.
                measurement_values = list(connection.execute(
                    f"""
                    SELECT 'conflictingApps' AS field, app.value AS value, count(DISTINCT e.session_id) AS session_count
                    FROM app_funnel_event AS e
                    CROSS JOIN LATERAL jsonb_array_elements_text(e.conflicting_apps) AS app(value)
                    WHERE {where} AND e.conflicting_apps IS NOT NULL
                    GROUP BY app.value
                    UNION ALL
                    SELECT 'holderKind', e.holder_kind, count(DISTINCT e.session_id)
                    FROM app_funnel_event AS e
                    WHERE {where} AND e.holder_kind IS NOT NULL
                    GROUP BY e.holder_kind
                    UNION ALL
                    SELECT 'usbProductId', e.usb_product_id::text, count(DISTINCT e.session_id)
                    FROM app_funnel_event AS e
                    WHERE {where} AND e.usb_product_id IS NOT NULL
                    GROUP BY e.usb_product_id
                    UNION ALL
                    SELECT 'usbInterfaceClass', e.usb_interface_class, count(DISTINCT e.session_id)
                    FROM app_funnel_event AS e
                    WHERE {where} AND e.usb_interface_class IS NOT NULL
                    GROUP BY e.usb_interface_class
                    UNION ALL
                    SELECT 'catalogFailureReason', e.catalog_failure_reason, count(DISTINCT e.session_id)
                    FROM app_funnel_event AS e
                    WHERE {where} AND e.catalog_failure_reason IS NOT NULL
                    GROUP BY e.catalog_failure_reason
                    """,
                    values * 5,
                ).fetchall())
            trend_rows: list[dict[str, Any]] = []
            if trend_bucket is not None:
                if trend_bucket not in {"hour", "day", "week", "month"}:
                    raise ValueError("invalid funnel trend bucket")
                # Hour buckets are real instants, like the map trend, so the
                # local hour repeated by a DST change stays two buckets.
                local_first = "timezone(%s, s.first_at)"
                bucket_sql = (
                    f"s.first_at - ({local_first} - date_trunc('hour', {local_first}))"
                    if trend_bucket == "hour" else f"date_trunc('{trend_bucket}', {local_first})"
                )
                trend_rows = list(connection.execute(
                    f"""
                    SELECT {bucket_sql} AS local_bucket,
                           count(*) AS session_count,
                           count(*) FILTER (WHERE s.connected) AS connected_count
                    FROM ({sessions_sql}) AS s
                    GROUP BY local_bucket
                    ORDER BY local_bucket
                    """,
                    [time_zone] * bucket_sql.count("%s") + values,
                ).fetchall())
        summary: dict[str, Any] = {
            "sessionCount": int(totals.get("session_count") or 0),
            "neverConnectedSessionCount": int(totals.get("never_connected_count") or 0),
            "approvedSessionCount": int(totals.get("approved_count") or 0),
            "neverConnectedWithoutSignalCount": int(totals.get("no_signal_count") or 0),
            "stages": [
                {"stage": row["stage"], "outcome": row["outcome"], "sessionCount": int(row["session_count"] or 0)}
                for row in stages
            ],
            "neverConnectedOutcomes": [
                {"outcome": row["outcome"], "sessionCount": int(row["session_count"] or 0)}
                for row in never_connected
            ],
            "modelsNeedingReview": [
                {"baseModel": row["base_model"], "outcome": row["outcome"],
                 "sessionCount": int(row["session_count"] or 0)}
                for row in models
            ],
        }
        if by_version:
            summary["versions"] = [
                {
                    "version": row["version"],
                    "sessionCount": int(row["session_count"] or 0),
                    "connectedSessionCount": int(row["connected_count"] or 0),
                    "approvedSessionCount": int(row["approved_count"] or 0),
                    "neverConnectedSessionCount": int(row["never_connected_count"] or 0),
                    "neverConnectedWithoutSignalCount": int(row["no_signal_count"] or 0),
                    "neverConnectedOutcomes": [
                        {"outcome": item["outcome"], "sessionCount": int(item["session_count"] or 0)}
                        for item in version_outcomes if item["version"] == row["version"]
                    ],
                }
                for row in version_rows
            ]
        if measurements:
            summary["measurements"] = {
                field: {
                    "reportedSessionCount": int(measurement_totals.get(column) or 0),
                    **({"emptySessionCount": int(measurement_totals.get("conflicting_apps_empty") or 0)}
                       if field == "conflictingApps" else {}),
                    "values": [
                        {"value": int(row["value"]) if field == "usbProductId" else row["value"],
                         "sessionCount": int(row["session_count"] or 0)}
                        for row in measurement_values if row["field"] == field
                    ],
                }
                for field, column in (
                    ("conflictingApps", "conflicting_apps"), ("holderKind", "holder_kind"),
                    ("usbProductId", "usb_product_id"), ("usbInterfaceClass", "usb_interface_class"),
                    ("catalogFailureReason", "catalog_failure_reason"),
                )
            }
        if trend_bucket is not None:
            zone = _overview_time_zone(time_zone)
            trend = []
            for row in trend_rows:
                local = row["local_bucket"]
                if isinstance(local, str):
                    local = datetime.fromisoformat(local)
                if not isinstance(local, datetime):
                    continue
                bucket_start = (local if local.tzinfo else local.replace(tzinfo=zone)).astimezone(timezone.utc)
                trend.append({
                    "bucket": bucket_start,
                    "sessionCount": int(row["session_count"] or 0),
                    "connectedSessionCount": int(row["connected_count"] or 0),
                })
            summary["trend"] = trend
        return summary

    def local_test_telemetry_summary(self) -> dict[str, Any]:
        """Return only purgeable local-test telemetry for the admin screen."""
        with self.connection() as connection:
            diagnostics = connection.execute(
                """
                SELECT count(*) AS event_count,
                       count(DISTINCT operation_id) AS operation_count,
                       COALESCE(array_agg(DISTINCT release_label ORDER BY release_label)
                           FILTER (WHERE release_label IS NOT NULL), ARRAY[]::text[]) AS labels
                FROM (
                    SELECT operation_id, release_label FROM compatibility_evidence_event
                    WHERE is_local_test IS TRUE
                    UNION ALL
                    SELECT operation_id, payload->>'releaseLabel' AS release_label
                    FROM map_update_diagnostic WHERE is_local_test IS TRUE
                ) diagnostic_events
                """
            ).fetchone() or {}
            maps = connection.execute(
                """
                SELECT count(*) AS event_count,
                       count(DISTINCT operation_id) AS operation_count,
                       COALESCE(array_agg(DISTINCT release_label ORDER BY release_label)
                           FILTER (WHERE release_label IS NOT NULL), ARRAY[]::text[]) AS labels
                FROM map_download_event
                WHERE is_local_test IS TRUE
                """
            ).fetchone() or {}
            operations = connection.execute(
                """
                SELECT count(*) AS operation_count
                FROM (
                    SELECT operation_id
                    FROM compatibility_evidence_event
                    WHERE is_local_test IS TRUE
                      AND operation_id IS NOT NULL
                    UNION
                    SELECT operation_id FROM map_update_diagnostic
                    WHERE is_local_test IS TRUE
                    UNION
                    SELECT operation_id
                    FROM map_download_event
                    WHERE is_local_test IS TRUE
                      AND operation_id IS NOT NULL
                ) local_operations
                """
            ).fetchone() or {}
            activity = list(connection.execute(
                """
                SELECT stream, release_label, outcome, count(*) AS event_count,
                       max(occurred_at) AS last_occurred_at
                FROM (
                    SELECT 'Compatibility' AS stream, release_label,
                           phase_outcome AS outcome, occurred_at
                    FROM compatibility_evidence_event WHERE is_local_test IS TRUE
                    UNION ALL
                    SELECT 'Update diagnostics' AS stream, payload->>'releaseLabel' AS release_label, outcome, occurred_at
                    FROM map_update_diagnostic WHERE is_local_test IS TRUE
                    UNION ALL
                    SELECT 'Map usage' AS stream, release_label, outcome, occurred_at
                    FROM map_download_event WHERE is_local_test IS TRUE
                ) local_activity
                GROUP BY stream, release_label, outcome
                ORDER BY last_occurred_at DESC, stream, release_label, outcome
                LIMIT 50
                """
            ).fetchall())
        labels = sorted(set(diagnostics.get("labels") or []) | set(maps.get("labels") or []))
        return {
            "diagnosticEventCount": int(diagnostics.get("event_count") or 0),
            "mapEventCount": int(maps.get("event_count") or 0),
            "operationCount": int(operations.get("operation_count") or 0),
            "releaseLabels": labels,
            "activity": activity,
        }

    def purge_local_test_telemetry(
        self,
        *,
        admin_user_id: int | None,
        request_id: str | None = None,
    ) -> dict[str, int]:
        """Atomically delete only server-classified local test events and support reports.

        The shared operation UUID is intentionally not used as the delete
        predicate: ``is_local_test`` is the immutable server-side boundary,
        so a malformed client can never cause production rows to be removed.
        """
        with self.connection() as connection:
            operation_row = connection.execute(
                """
                SELECT count(DISTINCT operation_id) AS operation_count
                FROM (
                    SELECT operation_id FROM compatibility_evidence_event
                    WHERE is_local_test IS TRUE
                    UNION
                    SELECT operation_id FROM map_update_diagnostic
                    WHERE is_local_test IS TRUE
                    UNION
                    SELECT operation_id FROM map_download_event
                    WHERE is_local_test IS TRUE
                ) AS local_operations
                """
            ).fetchone() or {}
            diagnostic_row = connection.execute(
                """
                WITH deleted AS (
                    DELETE FROM compatibility_evidence_event
                    WHERE is_local_test IS TRUE
                    RETURNING event_id
                )
                SELECT count(*) AS event_count FROM deleted
                """
            ).fetchone() or {}
            update_row = connection.execute(
                """
                WITH deleted AS (
                    DELETE FROM map_update_diagnostic
                    WHERE is_local_test IS TRUE
                    RETURNING event_id
                )
                SELECT count(*) AS event_count FROM deleted
                """
            ).fetchone() or {}
            map_row = connection.execute(
                """
                WITH deleted AS (
                    DELETE FROM map_download_event
                    WHERE is_local_test IS TRUE
                    RETURNING event_id
                )
                SELECT count(*) AS event_count FROM deleted
                """
            ).fetchone() or {}
            counts = {
                "diagnosticEventCount": int(diagnostic_row.get("event_count") or 0) + int(update_row.get("event_count") or 0),
                "mapEventCount": int(map_row.get("event_count") or 0),
                "operationCount": int(operation_row.get("operation_count") or 0),
            }
            self._insert_admin_audit(
                connection,
                admin_user_id=admin_user_id,
                action="telemetry.local_test_purged",
                target="local-test-telemetry",
                request_id=request_id,
                reason="Authenticated admin purge of server-classified local telemetry",
                details=counts,
            )
            report_row = connection.execute(
                """
                WITH deleted AS (
                    DELETE FROM support_report WHERE is_local_test IS TRUE RETURNING id
                )
                SELECT count(*) AS report_count FROM deleted
                """
            ).fetchone() or {}
            counts["supportReportCount"] = int(report_row.get("report_count") or 0)
            self._insert_admin_audit(
                connection,
                admin_user_id=admin_user_id,
                action="support_report.local_test_purged",
                target="local-test-support-reports",
                request_id=request_id,
                reason="Authenticated admin purge of server-classified local support reports",
                details={"supportReportCount": counts["supportReportCount"]},
            )
        return counts

    @staticmethod
    def _map_statistics_filter(filters: dict[str, Any], alias: str = "e") -> tuple[list[str], list[Any]]:
        clauses = [
            f"{alias}.is_local_test IS NOT TRUE",
            f"{alias}.statistics_exclusion_code IS NULL",
        ]
        values: list[Any] = []
        if filters.get("provider"):
            clauses.append(f"{alias}.provider_id = %s")
            values.append(filters["provider"])
        if filters.get("map"):
            clauses.append(f"COALESCE({alias}.map_package_id, {alias}.reported_map_id) = %s")
            values.append(filters["map"])
        if filters.get("region"):
            clauses.append(f"{alias}.region = %s")
            values.append(filters["region"])
        if filters.get("eventType"):
            clauses.append(f"{alias}.event_type = %s")
            values.append(filters["eventType"])
        if filters.get("outcome"):
            clauses.append(f"{alias}.outcome = %s")
            values.append(filters["outcome"])
        if filters.get("eventId"):
            clauses.append(f"{alias}.event_id = %s")
            values.append(filters["eventId"])
        if filters.get("dateFrom"):
            clauses.append(f"{alias}.occurred_at >= %s")
            values.append(filters["dateFrom"])
        if filters.get("dateTo"):
            clauses.append(f"{alias}.occurred_at <= %s")
            values.append(filters["dateTo"])
        clauses.extend(_distribution_clauses(filters, alias))
        return clauses, values

    @staticmethod
    def _compatibility_map_statistics_filter(
        filters: dict[str, Any], alias: str = "e",
    ) -> tuple[list[str], list[Any]]:
        """Build the compatibility fallback filter for fresh map results.

        Compatibility evidence has no package ID by design. A package filter
        therefore cannot safely claim a match. Only final failed or verified
        successful map results can be projected into map statistics. Custom
        results remain visible with unknown map/geography instead of being
        assigned a provider package.
        """
        clauses = [
            f"{alias}.is_local_test IS NOT TRUE",
            f"{alias}.statistics_exclusion_code IS NULL",
        ]
        values: list[Any] = []
        if filters.get("provider"):
            clauses.append(f"{alias}.provider = %s")
            values.append(filters["provider"])
        if filters.get("map"):
            clauses.append("1 = 0")
        if filters.get("eventId"):
            # Compatibility fallback rows have no stable map event identity.
            clauses.append("1 = 0")
        if filters.get("region"):
            clauses.append(f"{alias}.region = %s")
            values.append(filters["region"])
        if filters.get("eventType"):
            if filters["eventType"] in {"INSTALL_SUCCEEDED", "INSTALL_FAILED"}:
                clauses.append(f"{alias}.phase_outcome = %s")
                values.append("FAILED" if filters["eventType"] == "INSTALL_FAILED" else "SUCCEEDED")
            else:
                clauses.append("1 = 0")
        if filters.get("outcome"):
            if filters["outcome"] in {"SUCCEEDED", "FAILED"}:
                clauses.append(f"{alias}.phase_outcome = %s")
                values.append(filters["outcome"])
            else:
                clauses.append("1 = 0")
        for key, operator in (("dateFrom", ">="), ("dateTo", "<=")):
            if filters.get(key):
                clauses.append(f"{alias}.occurred_at {operator} %s")
                values.append(filters[key])
        clauses.extend(_distribution_clauses(filters, alias))
        return clauses, values

    def map_statistics(
        self,
        filters: dict[str, Any],
        *,
        trend_bucket: str | None = None,
        time_zone: str = "UTC",
    ) -> list[dict[str, Any]]:
        clauses, values = self._map_statistics_filter(filters)
        compatibility_clauses, compatibility_values = self._compatibility_map_statistics_filter(filters)
        effective = _effective_occurred_at_sql
        compatibility_clauses = [
            clause.replace("e.occurred_at", effective("e")) for clause in compatibility_clauses
        ]
        query = f"""
            WITH identified_map_events AS (
                SELECT e.*, {effective("e")} AS effective_occurred_at,
                    CASE
                        WHEN e.event_type IN ('DOWNLOAD_SUCCEEDED', 'DOWNLOAD_FAILED') AND e.acquisition_id IS NOT NULL
                            THEN 'acquisition:' || e.acquisition_id::text
                        WHEN e.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED') AND e.map_result_index IS NOT NULL
                            THEN 'install:' || e.operation_id::text || ':' || e.map_result_index::text
                        ELSE 'event:' || e.event_id::text
                    END AS logical_key
                FROM map_download_event e
                WHERE e.is_local_test IS NOT TRUE AND e.statistics_exclusion_code IS NULL
            ), map_result_flags AS (
                SELECT logical_key,
                    count(DISTINCT (provider_id, COALESCE(map_package_id, reported_map_id), region, component_kind,
                                    acquisition_purpose, event_type, outcome)) > 1 AS conflict
                FROM identified_map_events GROUP BY logical_key
            ), normalized_map_events AS (
                SELECT e.*, f.conflict AS map_conflict,
                       row_number() OVER (PARTITION BY e.logical_key ORDER BY e.effective_occurred_at, e.event_id) AS result_rank
                FROM identified_map_events e JOIN map_result_flags f USING (logical_key)
            ), classified_compatibility AS (
                SELECT
                    e.*,
                    {effective("e")} AS effective_occurred_at,
                    CASE
                        WHEN e.operation_id IS NOT NULL AND e.map_result_index IS NOT NULL
                            THEN e.operation_id::text || ':' || e.map_result_index::text
                        ELSE 'event:' || e.event_id::text
                    END AS result_key,
                    CASE
                        WHEN e.operation_id IS NOT NULL AND e.map_result_index IS NOT NULL
                            THEN e.operation_id::text || ':' || e.map_result_index::text
                        ELSE 'event:' || e.event_id::text
                    END AS operation_key,
                    terento_fresh_result_classification(
                        e.phase_outcome, e.automatic_finishing_result, e.write_started,
                        e.schema_version, e.app_build, e.release_label
                    ) AS result_classification
                FROM compatibility_evidence_event AS e
                WHERE e.is_local_test IS NOT TRUE
                  AND e.statistics_exclusion_code IS NULL
            ), result_flags AS (
                SELECT
                    result_key,
                    bool_or(result_classification = 'SUCCESS') AS has_success,
                    bool_or(result_classification = 'FAILURE') AS has_failure,
                    count(DISTINCT (result_classification, provider, region, canonical_device_model_id)) > 1 AS has_conflict
                FROM classified_compatibility
                GROUP BY result_key
            ), deduplicated_compatibility AS (
                SELECT DISTINCT ON (c.result_key)
                    c.*,
                    CASE
                        WHEN f.has_conflict THEN 'CONFLICT'
                        WHEN f.has_success THEN 'SUCCESS'
                        WHEN f.has_failure THEN 'FAILURE'
                        ELSE c.result_classification
                    END AS result_classification_effective
                FROM classified_compatibility AS c
                JOIN result_flags AS f USING (result_key)
                ORDER BY c.result_key, c.effective_occurred_at ASC NULLS LAST, c.event_id
            ), map_peer_counts AS (
                -- Legacy map terminals without a result index: how many main-map
                -- install terminals share their operation, provider and region.
                SELECT peer.operation_id, peer.provider_id,
                       COALESCE(peer_package.canonical_region_id, peer.region) AS region_key,
                       count(*) AS peer_count
                FROM normalized_map_events peer
                LEFT JOIN map_package peer_package ON peer_package.id = COALESCE(peer.map_package_id, peer.reported_map_id)
                WHERE peer.event_type IN ('INSTALL_SUCCEEDED','INSTALL_FAILED')
                  AND peer.component_kind IS DISTINCT FROM 'contours'
                GROUP BY peer.operation_id, peer.provider_id,
                         COALESCE(peer_package.canonical_region_id, peer.region)
            ), map_event_evidence AS (
                -- A direct failed map event enters the fresh denominator only
                -- when exactly one compatible diagnostic proves a started
                -- failure. Raw map events remain in Event detail regardless.
                SELECT
                    installed.event_id,
                    CASE WHEN installed.map_result_index IS NOT NULL THEN 1
                         ELSE COALESCE(max(peer_counts.peer_count), 0)
                    END AS map_candidate_count,
                    count(DISTINCT evidence.result_key) FILTER (
                        WHERE evidence.result_key IS NOT NULL
                    ) AS diagnostic_result_count,
                    bool_or(
                        evidence.result_classification_effective = 'FAILURE'
                    ) AS has_confirmed_failure,
                    bool_or(evidence.result_classification_effective <> 'SUCCESS') AS contradicts_success,
                    min(evidence.effective_occurred_at) AS diagnostic_occurred_at
                FROM map_download_event AS installed
                LEFT JOIN map_package AS installed_package
                  ON installed_package.id = COALESCE(installed.map_package_id, installed.reported_map_id)
                LEFT JOIN deduplicated_compatibility AS evidence
                  ON evidence.operation_id = installed.operation_id
                 AND evidence.provider = installed.provider_id
                 AND evidence.statistics_exclusion_code IS NULL
                 AND (
                     installed.map_result_index IS NULL
                     OR evidence.map_result_index = installed.map_result_index
                 )
                 AND (
                     installed.region IS NOT DISTINCT FROM evidence.region
                     OR (
                         installed_package.provider_id = installed.provider_id
                         AND evidence.region IN (
                             installed_package.provider_region_id,
                             installed_package.canonical_region_id,
                             installed_package.region
                         )
                         AND installed.region IN (
                             installed_package.provider_region_id,
                             installed_package.canonical_region_id,
                             installed_package.region
                         )
                     )
                 )
                LEFT JOIN map_peer_counts AS peer_counts
                  ON installed.map_result_index IS NULL
                 AND peer_counts.operation_id = installed.operation_id
                 AND peer_counts.provider_id = installed.provider_id
                 AND peer_counts.region_key IS NOT DISTINCT FROM
                     COALESCE(installed_package.canonical_region_id, installed.region)
                WHERE installed.is_local_test IS NOT TRUE
                  AND installed.statistics_exclusion_code IS NULL
                  AND installed.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')
                GROUP BY installed.event_id, installed_package.canonical_region_id
            ), compatibility_sibling_counts AS (
                SELECT operation_id, provider, region, count(*) AS sibling_count
                FROM deduplicated_compatibility
                WHERE operation_id IS NOT NULL
                GROUP BY operation_id, provider, region
            ), complete_compatibility_operations AS (
                SELECT
                    e.operation_key,
                    e.operation_id, e.event_id,
                    e.provider, e.region,
                    e.result_classification_effective
                FROM deduplicated_compatibility AS e
                LEFT JOIN compatibility_sibling_counts AS siblings
                  ON siblings.operation_id = e.operation_id
                 AND siblings.provider = e.provider
                 AND siblings.region IS NOT DISTINCT FROM e.region
                WHERE e.result_classification_effective IN ('SUCCESS', 'FAILURE')
                AND NOT EXISTS (
                    SELECT 1
                    FROM map_download_event AS installed
                    LEFT JOIN map_package AS installed_package
                      ON installed_package.id = COALESCE(installed.map_package_id, installed.reported_map_id)
                    LEFT JOIN map_event_evidence AS installed_evidence
                      ON installed_evidence.event_id = installed.event_id
                    WHERE installed.operation_id = e.operation_id
                      AND installed.provider_id = e.provider
                      AND (installed.map_result_index = e.map_result_index OR (
                          installed.map_result_index IS NULL AND
                          installed_evidence.map_candidate_count = 1 AND
                          COALESCE(siblings.sibling_count, 0) = 1
                      ))
                      AND installed.statistics_exclusion_code IS NULL
                      AND installed.component_kind IS DISTINCT FROM 'contours'

                      AND ((installed.event_type = 'INSTALL_SUCCEEDED' AND installed.outcome = 'SUCCEEDED')
                        OR (installed.event_type = 'INSTALL_FAILED' AND installed.outcome = 'FAILED'))
                      AND (
                          installed.region IS NOT DISTINCT FROM e.region
                          OR (
                              installed_package.provider_id = installed.provider_id
                              AND e.region IN (
                                  installed_package.provider_region_id,
                                  installed_package.canonical_region_id,
                                  installed_package.region
                              )
                              AND installed.region IN (
                                  installed_package.provider_region_id,
                                  installed_package.canonical_region_id,
                                  installed_package.region
                              )
                          )
                      )
                      AND installed.is_local_test IS NOT TRUE
                      AND installed.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')

                )
            ), compatibility_fallback AS (
                -- Each retained map result counts independently of its siblings.
                SELECT c.operation_key, c.provider AS provider_id, c.region,
                       CASE WHEN c.result_classification_effective = 'FAILURE'
                            THEN 'FAILED' ELSE 'SUCCEEDED' END AS outcome,
                       min({effective("e")}) AS first_occurred_at,
                       max({effective("e")}) AS last_occurred_at
                FROM complete_compatibility_operations AS c
                JOIN compatibility_evidence_event AS e
                  ON e.event_id = c.event_id
                WHERE {' AND '.join(compatibility_clauses)}
                GROUP BY c.operation_key, c.provider, c.region, c.result_classification_effective
            ), event_rows AS (
                SELECT
                    e.logical_key AS operation_key,
                    e.occurred_at AS source_occurred_at,
                    e.provider_id,
                    p.name AS provider_name,
                    COALESCE(e.map_package_id, mp.id) AS map_package_id,
                    mp.name AS map_package_name,
                    mp.map_type,
                    COALESCE(e.region, mp.region) AS region,
                    COALESCE(mp.geographic_region_id, mp.canonical_region_id) AS canonical_region_id,
                    mp.country AS region_country,
                    e.component_kind,
                    e.acquisition_purpose,
                    e.event_type,
                    e.outcome,
                    CASE WHEN evidence.diagnostic_result_count=1 AND evidence.map_candidate_count=1
                         THEN LEAST(e.effective_occurred_at, evidence.diagnostic_occurred_at) ELSE e.effective_occurred_at END AS occurred_at,
                    CASE
                        WHEN e.map_conflict OR e.result_rank <> 1 THEN FALSE
                        WHEN e.event_type IN ('INSTALL_SUCCEEDED','INSTALL_FAILED')
                             AND evidence.diagnostic_result_count > 0
                             AND (evidence.diagnostic_result_count <> 1 OR evidence.map_candidate_count <> 1) THEN FALSE
                        WHEN e.event_type NOT IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')
                            THEN TRUE
                        WHEN e.component_kind = 'contours' THEN FALSE
                        WHEN e.event_type = 'INSTALL_SUCCEEDED'
                             AND e.outcome = 'SUCCEEDED'
                             AND COALESCE(evidence.contradicts_success, FALSE) IS FALSE
                            THEN TRUE
                        WHEN e.event_type = 'INSTALL_FAILED'
                             AND e.outcome = 'FAILED'
                             AND evidence.diagnostic_result_count = 1
                             AND evidence.has_confirmed_failure IS TRUE
                            THEN TRUE
                        ELSE FALSE
                    END AS canonical_result
                FROM normalized_map_events AS e
                LEFT JOIN map_package AS mp ON mp.id = COALESCE(e.map_package_id, e.reported_map_id)
                LEFT JOIN map_provider AS p ON p.id = e.provider_id
                LEFT JOIN map_event_evidence AS evidence ON evidence.event_id = e.event_id
                WHERE {' AND '.join(clauses).replace('e.occurred_at', 'CASE WHEN evidence.diagnostic_result_count=1 AND evidence.map_candidate_count=1 THEN LEAST(e.effective_occurred_at, evidence.diagnostic_occurred_at) ELSE e.effective_occurred_at END')}
                UNION ALL
                SELECT
                    c.operation_key,
                    c.last_occurred_at AS source_occurred_at,
                    c.provider_id,
                    p.name AS provider_name,
                    -- Diagnostic-only results carry no map identity. Provider +
                    -- region is never a package or geography identity, so the
                    -- package, name, type, canonical region and country stay
                    -- unknown; only the reported region is retained.
                    NULL::text AS map_package_id,
                    NULL::text AS map_package_name,
                    NULL::text AS map_type,
                    c.region AS region,
                    NULL::text AS canonical_region_id,
                    NULL::text AS region_country,
                    NULL AS component_kind,
                    NULL::text AS acquisition_purpose,
                    CASE WHEN c.outcome = 'FAILED' THEN 'INSTALL_FAILED'
                         ELSE 'INSTALL_SUCCEEDED' END AS event_type,
                    c.outcome,
                    c.last_occurred_at AS occurred_at,
                    TRUE AS canonical_result
                FROM compatibility_fallback AS c
                LEFT JOIN map_provider AS p ON p.id = c.provider_id
            )
        """
        if trend_bucket is not None:
            bucket_expression = {
                "hour": "date_trunc('hour', local_occurred_at)",
                "day": "date_trunc('day', local_occurred_at)",
                "week": "date_trunc('week', local_occurred_at)",
                "month": "date_trunc('month', local_occurred_at)",
            }.get(trend_bucket)
            if bucket_expression is None:
                raise ValueError("invalid map statistics trend bucket")
            bucket_sql = ("occurred_at - (local_occurred_at - date_trunc('hour', local_occurred_at))"
                          if trend_bucket == "hour" else f"({bucket_expression} AT TIME ZONE %s)")
            group_sql = bucket_sql if trend_bucket == "hour" else bucket_expression
            query += f"""
            , localized_events AS (
                SELECT event_rows.*, timezone(%s, occurred_at) AS local_occurred_at
                FROM event_rows
            )
            SELECT
                {bucket_sql} AS bucket,
                count(DISTINCT operation_key) FILTER (
                    WHERE event_type = 'INSTALL_SUCCEEDED'
                      AND outcome = 'SUCCEEDED'
                      AND canonical_result
                      AND provider_id <> 'custom'
                ) AS success_count,
                count(DISTINCT operation_key) FILTER (
                    WHERE event_type = 'INSTALL_FAILED' AND outcome = 'FAILED'
                      AND canonical_result
                ) AS failed_count,
                count(DISTINCT operation_key) FILTER (
                    WHERE event_type = 'INSTALL_SUCCEEDED'
                      AND outcome = 'SUCCEEDED'
                      AND canonical_result
                      AND provider_id = 'custom'
                ) AS custom_count,
                count(DISTINCT operation_key) FILTER (
                    WHERE event_type = 'DOWNLOAD_SUCCEEDED' AND outcome = 'SUCCEEDED' AND canonical_result
                ) AS download_success_count,
                count(DISTINCT operation_key) FILTER (
                    WHERE event_type = 'DOWNLOAD_FAILED' AND outcome = 'FAILED' AND canonical_result
                ) AS download_failed_count,
                count(DISTINCT operation_key) FILTER (
                    WHERE event_type IN ('MAP_UPDATE_SUCCEEDED', 'MAP_UPDATE_FAILED')
                ) AS map_update_count,
                count(DISTINCT operation_key) FILTER (WHERE event_type = 'MAP_UPDATE_SUCCEEDED' AND outcome = 'SUCCEEDED') AS map_update_success_count,
                count(DISTINCT operation_key) FILTER (WHERE event_type = 'MAP_UPDATE_FAILED' AND outcome = 'FAILED') AS map_update_failed_count
            FROM localized_events
            GROUP BY {group_sql}
            ORDER BY bucket
            """
            values = compatibility_values + values + ([time_zone] if trend_bucket == "hour" else [time_zone, time_zone])
            with self.connection() as connection:
                _prefer_hash_joins(connection)
                _skip_jit_compilation(connection)
                return list(connection.execute(query, values).fetchall())

        query += """
            SELECT
                provider_id,
                provider_name,
                map_package_id,
                map_package_name,
                map_type,
                region,
                canonical_region_id,
                region_country,
                component_kind,
                acquisition_purpose,
                event_type,
                outcome,
                count(*) AS event_count,
                count(DISTINCT operation_key) FILTER (WHERE canonical_result)
                    AS operation_count,
                min(occurred_at) FILTER (WHERE canonical_result) AS first_occurred_at,
                max(occurred_at) FILTER (WHERE canonical_result) AS last_occurred_at,
                min(source_occurred_at) AS first_event_at, max(source_occurred_at) AS last_event_at
            FROM event_rows
                GROUP BY provider_id, provider_name, map_package_id, map_package_name, map_type,
                     region, canonical_region_id, region_country, component_kind, acquisition_purpose, event_type, outcome
            ORDER BY last_occurred_at DESC, provider_id,
                     map_package_id NULLS LAST, event_type, outcome
        """
        values = compatibility_values + values
        with self.connection() as connection:
            _prefer_hash_joins(connection)
            _skip_jit_compilation(connection)
            return list(connection.execute(query, values).fetchall())

    def map_statistics_trend(
        self,
        filters: dict[str, Any],
        *,
        period: str,
        time_zone: str = "UTC",
        include_web: bool = False,
        web_only: bool = False,
    ) -> tuple[list[dict[str, Any]], str]:
        now = datetime.now(timezone.utc)
        until = filters.get("dateTo") or now
        since = filters.get("dateFrom")
        if isinstance(since, datetime) and since.tzinfo is None:
            since = since.replace(tzinfo=timezone.utc)
        if period == "all" and isinstance(since, datetime):
            bucket = all_time_bucket(until - since.astimezone(timezone.utc))
        else:
            bucket = PERIOD_BUCKETS.get(period, "hour")
        rows = [] if web_only else [
            dict(row) for row in self.map_statistics(filters, trend_bucket=bucket, time_zone=time_zone)]
        if include_web or web_only:
            # Maps All sums app and web results, Maps Web shows web only
            # (owner decisions 2026-10-11 and 2026-10-13); App stays app-only.
            rows = combine_trend_rows(
                rows, self.web_installer_map_statistics(filters, trend_bucket=bucket, time_zone=time_zone),
                bucket=bucket, time_zone=time_zone,
            )
        if not rows:
            return [], bucket
        if not isinstance(since, datetime):
            since = min(
                (row.get("bucket") for row in rows if isinstance(row.get("bucket"), datetime)),
                default=now,
            )
        return _fill_overview_trend_buckets(
            [dict(row) for row in rows],
            bucket=bucket,
            since=since,
            until=until,
            all_time=period == "all",
            time_zone=time_zone,
        ), bucket

    def map_statistics_linkage(self, filters: dict[str, Any]) -> dict[str, Any]:
        """Match independent map results to watch evidence without changing aggregates.

        The client intentionally gives a map operation and its compatibility
        evidence the same random operation UUID when both sharing choices are
        enabled. Join at map-package/result granularity; a batch operation is
        not itself a fresh-install count. A result without mapResultIndex, or
        with conflicting provider/region identities, is intentionally not
        linked. Missing evidence is coverage loss, not a failed install.
        """
        population_filters = {
            key: value for key, value in filters.items()
            if key not in {"eventType", "outcome"}
        }
        clauses, values = self._map_statistics_filter(population_filters)
        query = f"""
            WITH conflicting_map_results AS (
                SELECT operation_id, map_result_index
                FROM map_download_event
                WHERE is_local_test IS NOT TRUE AND statistics_exclusion_code IS NULL
                  AND map_result_index IS NOT NULL AND component_kind IS DISTINCT FROM 'contours'
                  AND event_type IN ('INSTALL_SUCCEEDED','INSTALL_FAILED')
                GROUP BY operation_id,map_result_index
                HAVING count(DISTINCT (provider_id,COALESCE(map_package_id,reported_map_id),region,event_type,outcome)) > 1
            ), dated_map_events AS (
                SELECT e.*, LEAST(e.occurred_at,
                    min(e.occurred_at) OVER (PARTITION BY
                        CASE WHEN e.event_type IN ('INSTALL_SUCCEEDED','INSTALL_FAILED') AND e.map_result_index IS NOT NULL
                             THEN e.operation_id::text || ':' || e.map_result_index::text
                             ELSE 'event:' || e.event_id::text END),
                    (SELECT CASE WHEN count(DISTINCT CASE WHEN d.map_result_index IS NOT NULL
                                         THEN d.operation_id::text || ':' || d.map_result_index::text
                                         ELSE 'event:' || d.event_id::text END)=1 THEN min(d.occurred_at) END
                     FROM compatibility_evidence_event d
                     LEFT JOIN map_package package ON package.id=COALESCE(e.map_package_id,e.reported_map_id)
                     WHERE d.operation_id=e.operation_id AND d.provider=e.provider_id
                       AND d.is_local_test IS NOT TRUE AND d.statistics_exclusion_code IS NULL
                       AND (e.map_result_index IS NULL OR d.map_result_index=e.map_result_index)
                       AND (d.region IS NOT DISTINCT FROM e.region OR (
                           package.provider_id=e.provider_id
                           AND d.region IN (package.region,package.provider_region_id,package.canonical_region_id)
                           AND e.region IN (package.region,package.provider_region_id,package.canonical_region_id))))
                ) AS canonical_occurred_at
                FROM map_download_event e
                WHERE e.is_local_test IS NOT TRUE AND e.statistics_exclusion_code IS NULL
            ), map_operations AS (
                SELECT
                    e.operation_id,
                    e.map_result_index AS reported_result_index,
                    CASE WHEN e.map_result_index IS NOT NULL
                         THEN 'result:' || e.map_result_index::text
                         WHEN e.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')
                         THEN 'event:' || e.event_id::text ELSE 'acquisition' END AS result_identity,
                    COALESCE(e.operation_id::text, 'event:' || e.event_id::text) AS map_operation_key,
                    e.provider_id,
                    COALESCE(e.map_package_id, e.reported_map_id) AS map_package_id,
                    mp.provider_region_id AS map_provider_region,
                    mp.canonical_region_id AS map_canonical_region,
                    mp.region AS map_package_region,
                    COALESCE(
                        mp.canonical_region_id,
                        mp.provider_region_id,
                        mp.region,
                        e.region
                    ) AS map_region_key,
                    array_agg(DISTINCT e.region) FILTER (WHERE e.region IS NOT NULL)
                        AS map_reported_regions,
                    bool_or(e.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')) AS has_terminal,
                    bool_or(e.event_type = 'INSTALL_SUCCEEDED' AND e.outcome = 'SUCCEEDED') AS map_succeeded,
                    bool_or(e.event_type = 'INSTALL_FAILED' AND e.outcome = 'FAILED') AS map_failed,
                    count(DISTINCT (e.event_type, e.outcome)) FILTER (WHERE e.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')) > 1 AS map_conflict
                FROM dated_map_events AS e
                LEFT JOIN map_package AS mp ON mp.id = COALESCE(e.map_package_id, e.reported_map_id)
                WHERE {' AND '.join(clauses).replace('e.occurred_at', 'e.canonical_occurred_at')}
                  AND (e.event_type NOT IN ('INSTALL_SUCCEEDED','INSTALL_FAILED') OR e.component_kind IS DISTINCT FROM 'contours')
                  AND NOT EXISTS (SELECT 1 FROM conflicting_map_results conflict
                                  WHERE conflict.operation_id=e.operation_id AND conflict.map_result_index=e.map_result_index)
                GROUP BY e.operation_id, e.map_result_index,
                         CASE WHEN e.map_result_index IS NOT NULL THEN 'result:' || e.map_result_index::text
                              WHEN e.event_type IN ('INSTALL_SUCCEEDED', 'INSTALL_FAILED')
                              THEN 'event:' || e.event_id::text ELSE 'acquisition' END,
                         COALESCE(e.operation_id::text, 'event:' || e.event_id::text),
                         e.provider_id, COALESCE(e.map_package_id, e.reported_map_id), mp.provider_region_id,
                         mp.canonical_region_id, mp.region,
                         COALESCE(
                             mp.canonical_region_id,
                             mp.provider_region_id,
                             mp.region,
                             e.region
                         )
            ), map_region_counts AS (
                SELECT operation_id, provider_id, map_region_key,
                       count(DISTINCT map_package_id) AS map_count
                FROM map_operations
                GROUP BY operation_id, provider_id, map_region_key
            ), classified_compatibility AS (
                SELECT
                    e.*,
                    terento_fresh_result_classification(
                        e.phase_outcome, e.automatic_finishing_result, e.write_started,
                        e.schema_version, e.app_build, e.release_label
                    ) AS result_classification
                FROM compatibility_evidence_event AS e
                WHERE e.operation_id IS NOT NULL
                  AND e.map_result_index IS NOT NULL
                  AND e.is_local_test IS NOT TRUE
                  AND e.statistics_exclusion_code IS NULL
            ), compatibility_result_identities AS (
                SELECT DISTINCT operation_id, map_result_index, provider, region
                FROM classified_compatibility
            ), compatibility_identity_keys AS (
                SELECT operation_id, map_result_index
                FROM classified_compatibility
                GROUP BY operation_id, map_result_index
                HAVING count(DISTINCT COALESCE(canonical_device_model_id, '')) = 1
                   AND count(DISTINCT provider) = 1
                   AND count(DISTINCT region) = 1
            ), compatibility_aggregates AS (
                SELECT
                    e.operation_id,
                    e.map_result_index,
                    bool_or(e.write_started IS TRUE) AS write_started,
                    bool_or(
                        e.result_classification = 'SUCCESS'
                    ) AS has_success,
                    bool_or(e.result_classification = 'FAILURE') AS has_failure,
                    bool_or(e.result_classification = 'NOT_STARTED') AS has_not_started,
                    bool_or(e.result_classification = 'UNKNOWN') AS has_unknown
                FROM classified_compatibility AS e
                GROUP BY e.operation_id, e.map_result_index
            ), compatibility_operations AS (
                SELECT a.*, i.provider AS provider_id, i.region
                FROM compatibility_aggregates AS a
                JOIN compatibility_identity_keys AS k
                  ON k.operation_id = a.operation_id
                 AND k.map_result_index = a.map_result_index
                JOIN compatibility_result_identities AS i
                  ON i.operation_id = a.operation_id
                 AND i.map_result_index = a.map_result_index
            ), numbered_map_operations AS (
                SELECT m.*, row_number() OVER () AS map_operation_row
                FROM map_operations AS m
            ), linkage_candidates AS (
                -- Exactly one compatible diagnostic result may link a map result.
                SELECT m.map_operation_row, c.*,
                       count(*) OVER (PARTITION BY m.map_operation_row) AS candidate_count
                FROM numbered_map_operations AS m
                JOIN compatibility_operations AS c
                  ON c.operation_id = m.operation_id
                 AND c.provider_id = m.provider_id
                LEFT JOIN map_region_counts AS region_counts
                  ON region_counts.operation_id = m.operation_id
                 AND region_counts.provider_id = m.provider_id
                 AND region_counts.map_region_key = m.map_region_key
                WHERE (m.reported_result_index IS NULL OR c.map_result_index = m.reported_result_index)
                  AND (
                      c.region = ANY(COALESCE(m.map_reported_regions, ARRAY[]::text[]))
                      OR (
                          m.map_package_id IS NOT NULL
                          AND c.region IN (
                              m.map_provider_region,
                              m.map_canonical_region,
                              m.map_package_region
                          )
                          AND m.map_region_key IN (
                              m.map_provider_region,
                              m.map_canonical_region,
                              m.map_package_region
                          )
                      )
                  )
                  AND (m.reported_result_index IS NOT NULL OR region_counts.map_count = 1)
            ), linked_operations AS (
                SELECT
                    m.*,
                    (m.has_terminal AND NOT m.map_conflict AND
                      ((m.map_succeeded AND (c.operation_id IS NULL OR
                         (c.has_success AND NOT c.has_failure AND NOT c.has_not_started AND NOT c.has_unknown)))
                       OR (m.map_failed AND c.has_failure AND NOT c.has_success AND NOT c.has_not_started AND NOT c.has_unknown))) AS has_install_event,
                    c.operation_id AS compatibility_operation_id,
                    c.map_result_index,
                    c.write_started,
                    (c.has_success AND NOT c.has_failure AND NOT c.has_not_started
                        AND NOT c.has_unknown) AS operation_succeeded,
                    (c.has_failure AND NOT c.has_success AND NOT c.has_not_started
                        AND NOT c.has_unknown) AS fresh_failure
                FROM numbered_map_operations AS m
                LEFT JOIN linkage_candidates AS c
                  ON c.map_operation_row = m.map_operation_row
                 AND c.candidate_count = 1
            )
            SELECT
                count(DISTINCT map_operation_key) AS map_operation_count,
                count(DISTINCT operation_id) FILTER (WHERE operation_id IS NOT NULL)
                    AS map_session_count,
                count(DISTINCT map_operation_key) FILTER (WHERE compatibility_operation_id IS NOT NULL)
                    AS linked_operation_count,
                count(DISTINCT map_operation_key) FILTER (WHERE has_install_event)
                    AS map_installation_count,
                count(DISTINCT map_operation_key) FILTER (
                    WHERE has_install_event AND compatibility_operation_id IS NOT NULL
                ) AS linked_installation_count,
                count(DISTINCT map_operation_key) FILTER (
                    WHERE has_install_event AND compatibility_operation_id IS NULL
                ) AS map_only_installation_count,
                count(DISTINCT map_operation_key) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND (operation_succeeded OR fresh_failure)
                ) AS linked_write_started_install_count,
                count(DISTINCT map_operation_key) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND operation_succeeded
                ) AS linked_successful_install_count,
                count(DISTINCT map_operation_key) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND fresh_failure
                ) AS linked_failed_install_count,
                count(DISTINCT map_operation_key) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND write_started = FALSE
                ) AS linked_prewrite_failure_count,
                count(DISTINCT map_operation_key) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND NOT (operation_succeeded OR fresh_failure)
                ) AS linked_unclassified_install_count,
                round(
                    100.0 * count(DISTINCT map_operation_key) FILTER (
                        WHERE has_install_event AND compatibility_operation_id IS NOT NULL
                    ) / NULLIF(count(DISTINCT map_operation_key) FILTER (WHERE has_install_event), 0),
                    1
                ) AS linkage_rate
                ,count(*) FILTER (WHERE has_install_event)
                    AS fresh_map_attempt_count
                ,count(*) FILTER (
                    WHERE has_install_event AND compatibility_operation_id IS NOT NULL
                ) AS fresh_map_linked_diagnostic_count
                ,count(*) FILTER (
                    WHERE has_install_event AND compatibility_operation_id IS NULL
                ) AS fresh_map_missing_diagnostic_count
                ,count(*) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND (operation_succeeded OR fresh_failure)
                ) AS fresh_map_linked_write_started_install_count
                ,count(*) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND operation_succeeded
                ) AS fresh_map_linked_successful_install_count
                ,count(*) FILTER (
                    WHERE has_install_event
                      AND compatibility_operation_id IS NOT NULL
                      AND fresh_failure
                ) AS fresh_map_linked_failed_install_count
                ,round(
                    100.0 * count(*) FILTER (
                        WHERE has_install_event AND compatibility_operation_id IS NOT NULL
                    ) / NULLIF(count(*) FILTER (WHERE has_install_event), 0),
                    1
                ) AS fresh_map_coverage_rate
            FROM linked_operations
        """
        with self.connection() as connection:
            _prefer_hash_joins(connection)
            _skip_jit_compilation(connection)
            row = connection.execute(query, values).fetchone() or {}

        def integer(key: str) -> int:
            value = row.get(key)
            return int(value) if value is not None else 0

        linkage_rate = row.get("linkage_rate")
        return {
            "mapOperationCount": integer("map_operation_count"),
            "mapSessionCount": integer("map_session_count"),
            "mapInstallationCount": integer("map_installation_count"),
            "linkedOperationCount": integer("linked_operation_count"),
            "linkedInstallationCount": integer("linked_installation_count"),
            "mapOnlyInstallationCount": integer("map_only_installation_count"),
            "linkedWriteStartedInstallCount": integer("linked_write_started_install_count"),
            "linkedSuccessfulInstallCount": integer("linked_successful_install_count"),
            "linkedFailedInstallCount": integer("linked_failed_install_count"),
            "linkedPrewriteFailureCount": integer("linked_prewrite_failure_count"),
            "linkedUnclassifiedInstallCount": integer("linked_unclassified_install_count"),
            "freshMapAttemptCount": integer("fresh_map_attempt_count"),
            "freshMapLinkedDiagnosticCount": integer("fresh_map_linked_diagnostic_count"),
            "freshMapMissingDiagnosticCount": integer("fresh_map_missing_diagnostic_count"),
            "freshMapLinkedWriteStartedInstallCount": integer("fresh_map_linked_write_started_install_count"),
            "freshMapLinkedSuccessfulInstallCount": integer("fresh_map_linked_successful_install_count"),
            "freshMapLinkedFailedInstallCount": integer("fresh_map_linked_failed_install_count"),
            "freshMapDiagnosticCoverageRate": (
                float(row["fresh_map_coverage_rate"])
                if row.get("fresh_map_coverage_rate") is not None else None
            ),
            "linkageRate": float(linkage_rate) if linkage_rate is not None else None,
        }

    def map_size_targets(self) -> list[dict[str, Any]]:
        query = """
            SELECT
                mv.id,
                mv.map_id,
                mv.version_year,
                mv.version_month,
                mv.source_url,
                mv.file_size_bytes,
                mv.download_size_bytes,
                mv.install_size_bytes,
                mv.install_payload_path
            FROM map_version AS mv
            JOIN map AS m ON m.id = mv.map_id
            JOIN map_provider AS p ON p.id = m.provider_id
            WHERE p.id = 'freizeitkarte'
            ORDER BY mv.map_id, mv.version_year, mv.version_month
        """
        with self.connection() as connection:
            return list(connection.execute(query).fetchall())

    def update_map_size_metadata(
        self,
        *,
        version_id: int,
        download_size_bytes: int | None,
        install_size_bytes: int | None,
        install_payload_path: str | None,
        measurement_method: str | None,
        warning: str | None,
    ) -> bool:
        if download_size_bytes is not None and download_size_bytes < 0:
            raise ValueError("download size cannot be negative")
        if install_size_bytes is not None and install_size_bytes < 0:
            raise ValueError("install size cannot be negative")
        with self.connection() as connection:
            existing = connection.execute(
                """
                SELECT file_size_bytes, download_size_bytes, install_size_bytes,
                       install_payload_path, size_measurement_method
                FROM map_version
                WHERE id = %s
                """,
                (version_id,),
            ).fetchone()
            if existing is None:
                raise ValueError(f"map version does not exist: {version_id}")

            next_download = (
                download_size_bytes
                if download_size_bytes is not None
                else existing["download_size_bytes"] or existing["file_size_bytes"]
            )
            next_install = (
                install_size_bytes
                if install_size_bytes is not None
                else existing["install_size_bytes"]
            )
            next_payload_path = (
                install_payload_path
                if install_size_bytes is not None
                else existing["install_payload_path"]
            )
            next_method = measurement_method or existing["size_measurement_method"]
            changed = (
                existing["file_size_bytes"] != next_download
                or existing["download_size_bytes"] != next_download
                or existing["install_size_bytes"] != next_install
                or existing["install_payload_path"] != next_payload_path
                or existing["size_measurement_method"] != next_method
            )
            connection.execute(
                """
                UPDATE map_version
                SET
                    file_size_bytes = COALESCE(%s, file_size_bytes),
                    download_size_bytes = COALESCE(%s, download_size_bytes, file_size_bytes),
                    install_size_bytes = COALESCE(%s, install_size_bytes),
                    install_payload_path = CASE
                        WHEN %s::bigint IS NOT NULL THEN %s
                        ELSE install_payload_path
                    END,
                    size_measurement_method = COALESCE(%s, size_measurement_method),
                    size_measured_at = CASE
                        WHEN %s::text IS NOT NULL THEN now()
                        ELSE size_measured_at
                    END,
                    size_measurement_warning = %s,
                    updated_at = CASE WHEN %s::boolean THEN now() ELSE updated_at END
                WHERE id = %s
                """,
                (
                    download_size_bytes,
                    download_size_bytes,
                    install_size_bytes,
                    install_size_bytes,
                    install_payload_path,
                    measurement_method,
                    measurement_method,
                    warning,
                    changed,
                    version_id,
                ),
            )
        return changed

    def installation_policy_snapshot(self) -> tuple[list[dict[str, Any]], datetime]:
        """Return the Garmin catalog fields used to decide map-write access.

        Historical rows remain available for identity resolution. Authorization
        consumes only active/map capability plus identity fields; support status
        and public compatibility evidence are intentionally not projected.
        """
        query = """
            SELECT
                dm.id AS device_id,
                dm.manufacturer,
                dm.model,
                dm.canonical_model,
                dm.variant,
                dm.case_size_mm,
                dm.display_type,
                dm.screen_technology,
                dm.solar,
                dm.inreach,
                dm.active,
                dm.map_capable
            FROM device_model AS dm
            WHERE lower(dm.manufacturer) = 'garmin'
            ORDER BY dm.id
        """
        updated_at_query = """
            SELECT COALESCE(MAX(changed_at), TIMESTAMPTZ 'epoch') AS updated_at
            FROM (
                SELECT updated_at AS changed_at FROM device_model
                WHERE lower(manufacturer) = 'garmin'
            ) AS changes
        """
        with self.connection() as connection:
            rows = list(connection.execute(query).fetchall())
            updated_row = connection.execute(updated_at_query).fetchone()
        updated_at = updated_row["updated_at"]
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        return rows, updated_at

    def device_catalog_snapshot(self) -> tuple[list[dict[str, Any]], datetime]:
        query = """
            SELECT
                f.id AS family_id,
                f.manufacturer AS family_manufacturer,
                f.name AS family_name,
                f.canonical_name AS family_canonical_name,
                dm.id AS device_id,
                dm.manufacturer,
                dm.model,
                dm.canonical_model,
                dm.variant,
                dm.case_size_mm,
                dm.display_type,
                dm.screen_technology, dm.solar, dm.inreach, dm.specification_source, dm.specification_evidence,
                dm.part_number,
                dm.product_url,
                dm.source_url,
                dm.source_image_url,
                dm.active,
                dm.map_capable,
                dm.first_seen_at,
                dm.last_seen_at,
                asset.asset_type,
                asset.status AS asset_status,
                asset.url AS asset_url,
                asset.sha256 AS asset_sha256,
                asset.width AS asset_width,
                asset.height AS asset_height,
                asset.mime_type AS asset_mime_type,
                asset.asset_version,
                asset.scope AS asset_scope,
                asset.attribution AS asset_attribution,
                asset.source_type AS asset_source_type,
                asset.source_brand AS asset_source_brand,
                asset.attribution_required AS asset_attribution_required,
                asset.storage_key AS asset_storage_key
            FROM device_model AS dm
            JOIN device_family AS f ON f.id = dm.family_id
            LEFT JOIN LATERAL (
                SELECT da.*
                FROM device_asset AS da
                LEFT JOIN device_model AS owner ON owner.id = da.device_model_id
                WHERE da.device_model_id = dm.id
                   OR (da.scope = 'FAMILY' AND owner.family_id = dm.family_id)
                   OR (
                       da.scope IN ('MODEL', 'MODEL_SIZE')
                       AND owner.canonical_model = dm.canonical_model
                       AND (
                           da.scope = 'MODEL'
                           OR owner.case_size_mm IS NOT DISTINCT FROM dm.case_size_mm
                       )
                   )
                   OR (da.scope = 'GENERIC' AND da.device_model_id IS NULL)
                ORDER BY
                    CASE
                        WHEN da.status = 'AVAILABLE' AND da.device_model_id = dm.id
                            AND da.scope = 'EXACT_VARIANT' THEN 0
                        WHEN da.status = 'AVAILABLE' AND da.device_model_id = dm.id
                            AND da.scope = 'MODEL_SIZE' THEN 1
                        WHEN da.status = 'AVAILABLE' AND da.device_model_id = dm.id
                            AND da.scope = 'MODEL' THEN 2
                        WHEN da.status = 'AVAILABLE' AND da.scope = 'FAMILY' THEN 3
                        WHEN da.status = 'AVAILABLE' AND da.scope = 'GENERIC' THEN 4
                        WHEN da.status = 'MISSING' THEN 10
                        ELSE 20
                    END,
                    da.updated_at DESC,
                    da.id DESC
                LIMIT 1
            ) AS asset ON TRUE
            WHERE dm.collector_managed = TRUE
            ORDER BY dm.id
        """
        updated_at_query = """
            SELECT COALESCE(MAX(changed_at), TIMESTAMPTZ 'epoch') AS updated_at
            FROM (
                SELECT updated_at AS changed_at FROM device_family
                UNION ALL
                SELECT updated_at AS changed_at
                FROM device_model
                WHERE collector_managed = TRUE
                UNION ALL
                SELECT updated_at AS changed_at FROM device_asset
            ) AS changes
        """
        with self.connection() as connection:
            rows = list(connection.execute(query).fetchall())
            updated_row = connection.execute(updated_at_query).fetchone()

        updated_at = updated_row["updated_at"]
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        return rows, updated_at

    def admin_device_snapshot(self) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """Return one aggregate row per exact Garmin catalog record.

        Compatibility evidence is joined only through the canonical catalog
        device ID. Legacy/model-string joins are deliberately excluded so a
        47 mm and 51 mm variant can never inherit one another's counts.

        The statistics view is evaluated once per request (materialized CTE).
        A per-device LATERAL over the view re-aggregated every evidence row
        and re-ran its review lookup for every catalog row (devices x view
        rows), which made Installations and Devices take seconds.
        """
        query = """
            WITH model_statistics AS MATERIALIZED (
                SELECT * FROM compatibility_model_statistics AS s
            ), """ + WEB_MODEL_COUNTS_CTE + """
            SELECT
                f.id AS family_id,
                f.name AS family_name,
                f.canonical_name AS family_canonical_name,
                dm.id AS device_id,
                dm.manufacturer,
                dm.model,
                dm.canonical_model,
                dm.variant,
                dm.case_size_mm,
                dm.display_type,
                dm.screen_technology, dm.solar, dm.inreach, dm.specification_source, dm.specification_evidence,
                (SELECT jsonb_agg(to_jsonb(mapping) || jsonb_build_object('history', (SELECT jsonb_agg(to_jsonb(a) ORDER BY a.id) FROM device_identity_mapping_audit a WHERE a.mapping_id=mapping.id)) ORDER BY mapping.kind,mapping.value,mapping.id)
                 FROM device_identity_mapping mapping WHERE mapping.device_model_id=dm.id) AS identity_mappings,
                dm.part_number,
                dm.product_url,
                dm.source_url,
                dm.source_image_url,
                dm.active,
                dm.record_source,
                dm.collector_managed,
                dm.consecutive_missed_collections,
                dm.first_seen_at,
                dm.last_seen_at,
                dm.created_at,
                dm.updated_at,
                dm.map_capable,
                dm.support_status,
                dm.first_seen_collection_run_id,
                dm.last_seen_collection_run_id,
                asset.asset_type,
                asset.status AS asset_status,
                asset.url AS asset_url,
                asset.sha256 AS asset_sha256,
                asset.width AS asset_width,
                asset.height AS asset_height,
                asset.mime_type AS asset_mime_type,
                asset.asset_version,
                COALESCE(usb.identities, '[]'::jsonb) AS usb_identities,
                COALESCE(evidence.attempts, 0) AS attempted_install_count,
                COALESCE(evidence.successful, 0) AS successful_install_count,
                COALESCE(public_review.successful_install_count, 0) AS compatibility_successful_install_count,
                COALESCE(evidence.failed, 0) AS failed_install_count,
                COALESCE(evidence.app_store_attempts, 0) AS app_store_attempted_install_count,
                COALESCE(evidence.app_store_successful, 0) AS app_store_successful_install_count,
                COALESCE(evidence.app_store_failed, 0) AS app_store_failed_install_count,
                evidence.first_success,
                evidence.last_success,
                evidence.last_evidence,
                public_review.compatibility_identity AS public_compatibility_identity,
                public_review.review_status AS public_review_status,
                COALESCE(public_review.public_statistics_enabled, false) AS public_statistics_enabled,
                public_review.public_display_name,
                device_review.review_status AS device_review_status,
                COALESCE(device_review.public_statistics_enabled, false) AS device_public_statistics_enabled,
                """ + _WEB_MODEL_COLUMNS + """,
                latest.id AS latest_successful_sync_id,
                latest.started_at AS latest_successful_sync_started_at,
                latest.finished_at AS latest_successful_sync_finished_at,
                latest.status AS latest_successful_sync_status,
                latest.records_total_before AS latest_records_total_before,
                latest.records_total_after AS latest_records_total_after,
                latest.records_added AS latest_records_added,
                latest.records_updated AS latest_records_updated
            FROM device_model AS dm
            JOIN device_family AS f ON f.id = dm.family_id
            LEFT JOIN web_model_counts AS w ON w.canonical_device_model_id = dm.id
            -- Publication of a model with no app identity yet (migration 102).
            LEFT JOIN compatibility_model_review AS device_review ON device_review.device_model_id = dm.id
            LEFT JOIN LATERAL (
                SELECT da.asset_type, da.status, da.url, da.sha256,
                       da.width, da.height, da.mime_type, da.asset_version
                FROM device_asset AS da
                WHERE da.device_model_id = dm.id
                  AND da.status = 'AVAILABLE'
                ORDER BY da.updated_at DESC, da.id DESC
                LIMIT 1
            ) AS asset ON TRUE
            LEFT JOIN LATERAL (
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'vendorId', ui.vendor_id,
                        'productId', ui.product_id,
                        'source', ui.source,
                        'confidence', ui.confidence
                    ) ORDER BY ui.vendor_id, ui.product_id
                ) AS identities
                FROM device_usb_identity AS ui
                WHERE ui.device_model_id = dm.id
            ) AS usb ON TRUE
            LEFT JOIN LATERAL (
                SELECT
                    s.attempted_install_count AS attempts,
                    s.successful_install_count AS successful,
                    s.failed_install_count AS failed,
                    (SELECT min(e.occurred_at) FROM compatibility_evidence_event e
                     WHERE e.canonical_device_model_id = dm.id
                       AND e.is_local_test IS NOT TRUE AND e.statistics_exclusion_code IS NULL
                       AND e.phase_outcome = 'SUCCEEDED'
                       AND e.automatic_finishing_result = 'VERIFIED'
                       AND NOT EXISTS (
                           SELECT 1 FROM compatibility_evidence_event other
                           WHERE e.operation_id IS NOT NULL AND e.map_result_index IS NOT NULL
                             AND other.operation_id=e.operation_id AND other.map_result_index=e.map_result_index
                             AND other.is_local_test IS NOT TRUE AND other.statistics_exclusion_code IS NULL
                             AND (other.canonical_device_model_id IS DISTINCT FROM e.canonical_device_model_id
                               OR other.provider IS DISTINCT FROM e.provider OR other.region IS DISTINCT FROM e.region
                               OR other.phase_outcome IS DISTINCT FROM 'SUCCEEDED'
                               OR other.automatic_finishing_result IS DISTINCT FROM 'VERIFIED')
                       )) AS first_success,
                    s.last_success, s.last_evidence,
                    s.app_store_attempted_install_count AS app_store_attempts,
                    s.app_store_successful_install_count AS app_store_successful,
                    s.app_store_failed_install_count AS app_store_failed
                FROM model_statistics AS s
                WHERE s.canonical_device_model_id = dm.id
            ) AS evidence ON TRUE
            LEFT JOIN LATERAL (
                SELECT s.compatibility_identity, s.review_status,
                       s.successful_install_count,
                       s.public_statistics_enabled, s.public_display_name,
                       s.last_evidence
                FROM model_statistics AS s
                WHERE s.canonical_device_model_id = dm.id
                ORDER BY s.last_evidence DESC NULLS LAST
                LIMIT 1
            ) AS public_review ON TRUE
            LEFT JOIN LATERAL (
                SELECT r.*
                FROM device_collection_run AS r
                WHERE r.status = 'SUCCEEDED'
                ORDER BY r.finished_at DESC NULLS LAST, r.id DESC
                LIMIT 1
            ) AS latest ON TRUE
            ORDER BY dm.model, dm.case_size_mm NULLS LAST, dm.variant, dm.id
        """
        with self.connection() as connection:
            _skip_jit_compilation(connection)
            rows = list(connection.execute(query).fetchall())
            latest = connection.execute(
                """
                SELECT id, started_at, finished_at, status,
                       records_total_before, records_total_after,
                       records_added, records_updated
                FROM device_collection_run
                WHERE status = 'SUCCEEDED'
                ORDER BY finished_at DESC NULLS LAST, id DESC
                LIMIT 1
                """
            ).fetchone()

        sync = dict(latest) if latest else None
        return rows, sync

    def upsert_collected_devices(
        self,
        records: list[CollectedDevice],
        *,
        collection_complete: bool = True,
    ) -> dict[str, Any]:
        if not records:
            raise ValueError("Garmin collector returned no records")

        family_query = """
            INSERT INTO device_family (
                id, manufacturer, name, canonical_name, source_url
            ) VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                manufacturer = EXCLUDED.manufacturer,
                name = EXCLUDED.name,
                canonical_name = EXCLUDED.canonical_name,
                source_url = EXCLUDED.source_url,
                updated_at = CASE
                    WHEN (
                        device_family.manufacturer,
                        device_family.name,
                        device_family.canonical_name,
                        device_family.source_url
                    ) IS DISTINCT FROM (
                        EXCLUDED.manufacturer,
                        EXCLUDED.name,
                        EXCLUDED.canonical_name,
                        EXCLUDED.source_url
                    ) THEN now()
                    ELSE device_family.updated_at
                END
        """
        model_query = """
            INSERT INTO device_model (
                id, family_id, manufacturer, model, canonical_model, variant,
                case_size_mm, display_type, part_number, product_url, source_url,
                source_image_url, map_capable, record_source, collector_managed
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'CURRENT_RETAIL', TRUE)
            ON CONFLICT (id) DO UPDATE SET
                family_id = EXCLUDED.family_id,
                manufacturer = EXCLUDED.manufacturer,
                model = EXCLUDED.model,
                canonical_model = EXCLUDED.canonical_model,
                variant = EXCLUDED.variant,
                case_size_mm = EXCLUDED.case_size_mm,
                display_type = EXCLUDED.display_type,
                part_number = COALESCE(EXCLUDED.part_number, device_model.part_number),
                product_url = EXCLUDED.product_url,
                source_url = EXCLUDED.source_url,
                source_image_url = EXCLUDED.source_image_url,
                map_capable = COALESCE(device_model.map_capable, EXCLUDED.map_capable),
                record_source = 'CURRENT_RETAIL',
                collector_managed = TRUE,
                active = TRUE,
                consecutive_missed_collections = 0,
                last_seen_at = now(),
                updated_at = CASE
                    WHEN (
                        device_model.family_id,
                        device_model.manufacturer,
                        device_model.model,
                        device_model.canonical_model,
                        device_model.variant,
                        device_model.case_size_mm,
                        device_model.display_type,
                        device_model.part_number,
                        device_model.product_url,
                        device_model.source_url,
                        device_model.source_image_url
                    ) IS DISTINCT FROM (
                        EXCLUDED.family_id,
                        EXCLUDED.manufacturer,
                        EXCLUDED.model,
                        EXCLUDED.canonical_model,
                        EXCLUDED.variant,
                        EXCLUDED.case_size_mm,
                        EXCLUDED.display_type,
                        COALESCE(EXCLUDED.part_number, device_model.part_number),
                        EXCLUDED.product_url,
                        EXCLUDED.source_url,
                        EXCLUDED.source_image_url
                    ) OR device_model.active = FALSE
                      OR device_model.consecutive_missed_collections >= %s
                    THEN now()
                    ELSE device_model.updated_at
                END
        """

        seen_ids = [record.id for record in records]
        with self.connection() as connection:
            total_before = int(
                connection.execute("SELECT count(*) AS count FROM device_model").fetchone()["count"]
            )
            existing_rows = {
                row["id"]: row
                for row in connection.execute(
                    """
                    SELECT id, family_id, manufacturer, model, canonical_model, variant,
                           case_size_mm, display_type, part_number, product_url,
                           source_url, source_image_url, active, screen_technology, solar, inreach,
                           map_capable, consecutive_missed_collections
                    FROM device_model
                    WHERE id = ANY(%s)
                    """,
                    (seen_ids,),
                ).fetchall()
            }
            added_ids: list[str] = []
            updated_ids: list[str] = []
            for record in records:
                existing = existing_rows.get(record.id)
                image_url = collected_image_url(record.source_image_url, existing and existing["source_image_url"])
                if existing is None:
                    added_ids.append(record.id)
                else:
                    incoming_part_number = record.part_number or existing["part_number"]
                    incoming_values = (
                        record.family_id,
                        record.manufacturer,
                        record.model,
                        record.canonical_model,
                        record.variant,
                        record.case_size_mm,
                        record.display_type,
                        incoming_part_number,
                        record.product_url,
                        record.source_url,
                        image_url,
                    )
                    existing_values = tuple(existing[key] for key in (
                        "family_id", "manufacturer", "model", "canonical_model", "variant",
                        "case_size_mm", "display_type", "part_number", "product_url",
                        "source_url", "source_image_url",
                    ))
                    specifications_changed = any(value is not None and value != existing.get(key)
                        for key, value in (("screen_technology", record.screen_technology), ("solar", record.solar), ("inreach", record.inreach)))
                    # An Unknown Maps value filled from specification evidence is a change.
                    specifications_changed = specifications_changed or (
                        existing.get("map_capable") is None and record.map_capable is not None
                    )
                    returning_from_retirement = (
                        int(existing.get("consecutive_missed_collections") or 0) >= RETAIL_RETIREMENT_MISSED_RUNS
                    )
                    if (existing["active"] is False or returning_from_retirement
                            or incoming_values != existing_values or specifications_changed):
                        updated_ids.append(record.id)
                connection.execute(
                    family_query,
                    (
                        record.family_id,
                        record.manufacturer,
                        record.family_name,
                        record.family_id.removeprefix("garmin-")
                        or record.family_name.lower(),
                        record.source_url,
                    ),
                )
                connection.execute(
                    model_query,
                    (
                        record.id,
                        record.family_id,
                        record.manufacturer,
                        record.model,
                        record.canonical_model,
                        record.variant,
                        record.case_size_mm,
                        record.display_type,
                        record.part_number,
                        record.product_url,
                        record.source_url,
                        image_url,
                        # Owner rule 2026-10-06: a new model's Maps value comes
                        # only from official specification evidence (True or
                        # False); without it the model stays Unknown (NULL,
                        # installation PENDING). A model-name prefix never
                        # stores a value, and a stored value is never replaced.
                        record.map_capable,
                        RETAIL_RETIREMENT_MISSED_RUNS,
                    ),
                )

                self.enrich_device_specifications(connection, record.id,
                    {"screen_technology": record.screen_technology, "solar": record.solar, "inreach": record.inreach,
                     "map_capable": record.map_capable},
                    record.product_url, "official-product-specifications", record.retail_skus,
                    evidence_fields={"map_capable": record.map_evidence_row} if record.map_capable is not None else None)

                connection.execute(
                    """
                    INSERT INTO device_asset (
                        device_model_id, asset_type, status, scope
                    ) VALUES (%s, 'product-image', 'MISSING', 'MODEL')
                    ON CONFLICT (device_model_id, asset_type, scope) DO NOTHING
                    """,
                    (record.id,),
                )

            if collection_complete:
                # Owner rule 2026-10-09: a model that leaves Garmin's current
                # category is retired from retail, not deactivated. It keeps
                # active = TRUE so owners of discontinued watches keep the
                # catalog Maps decision; retirement is the missed-run counter
                # reaching RETAIL_RETIREMENT_MISSED_RUNS. A model seen again
                # resets the counter and is current retail again.
                retired_ids = [
                    row["id"]
                    for row in connection.execute(
                        """
                        SELECT id
                        FROM device_model
                        WHERE id <> ALL(%s)
                          AND collector_managed = TRUE
                          AND consecutive_missed_collections + 1 = %s
                        """,
                        (seen_ids, RETAIL_RETIREMENT_MISSED_RUNS),
                    ).fetchall()
                ]
                connection.execute(
                    """
                    UPDATE device_model
                    SET
                        consecutive_missed_collections = CASE
                            WHEN id = ANY(%s) THEN 0
                            ELSE LEAST(consecutive_missed_collections + 1, 32767)
                        END,
                        updated_at = CASE
                            WHEN id <> ALL(%s)
                             AND consecutive_missed_collections + 1 = %s
                            THEN now()
                            ELSE updated_at
                        END
                    WHERE collector_managed = TRUE
                    """,
                    (seen_ids, seen_ids, RETAIL_RETIREMENT_MISSED_RUNS),
                )
                updated_ids.extend(
                    device_id for device_id in retired_ids
                    if device_id not in updated_ids
                )

            total_after = int(
                connection.execute("SELECT count(*) AS count FROM device_model").fetchone()["count"]
            )

        return {
            "records_total_before": total_before,
            "records_total_after": total_after,
            "records_added": len(added_ids),
            "records_updated": len(updated_ids),
            "added_ids": added_ids,
            "updated_ids": updated_ids,
            "seen_ids": seen_ids,
        }

    def record_device_collection_run(
        self,
        *,
        source_url: str,
        started_at: datetime,
        finished_at: datetime,
        status: str,
        discovered_count: int,
        canonical_count: int,
        warning_count: int,
        diagnostics: dict[str, Any],
        records_total_before: int = 0,
        records_total_after: int = 0,
        records_added: int = 0,
        records_updated: int = 0,
        added_ids: list[str] | None = None,
        seen_ids: list[str] | None = None,
    ) -> None:
        import json

        with self.connection() as connection:
            run = connection.execute(
                """
                INSERT INTO device_collection_run (
                    source_url, started_at, finished_at, status,
                    discovered_count, canonical_count, warning_count,
                    diagnostics_json, records_total_before, records_total_after,
                    records_added, records_updated
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    source_url,
                    started_at,
                    finished_at,
                    status,
                    discovered_count,
                    canonical_count,
                    warning_count,
                    json.dumps(diagnostics, ensure_ascii=False),
                    records_total_before,
                    records_total_after,
                    records_added,
                    records_updated,
                ),
            ).fetchone()
            run_id = run["id"]
            if seen_ids:
                connection.execute(
                    """
                    UPDATE device_model
                    SET last_seen_collection_run_id = %s
                    WHERE id = ANY(%s)
                    """,
                    (run_id, seen_ids),
                )
            if added_ids:
                connection.execute(
                    """
                    UPDATE device_model
                    SET first_seen_collection_run_id = COALESCE(first_seen_collection_run_id, %s)
                    WHERE id = ANY(%s)
                    """,
                    (run_id, added_ids),
                )

    def upsert_device_asset(
        self,
        *,
        device_model_id: str | None,
        asset_type: str,
        status: str,
        scope: str,
        url: str | None = None,
        storage_key: str | None = None,
        sha256: str | None = None,
        width: int | None = None,
        height: int | None = None,
        mime_type: str | None = None,
        source_url: str | None = None,
        license_information: str | None = None,
        attribution: str | None = None,
        source_type: str | None = None,
        source_brand: str | None = None,
        attribution_required: bool | None = None,
        asset_version: int | None = None,
    ) -> None:
        allowed_statuses = {"MISSING", "PENDING_REVIEW", "AVAILABLE", "DEPRECATED"}
        allowed_scopes = {"FAMILY", "MODEL", "MODEL_SIZE", "EXACT_VARIANT", "GENERIC"}
        if status not in allowed_statuses:
            raise ValueError("unsupported device asset status")
        if scope not in allowed_scopes:
            raise ValueError("unsupported device asset scope")
        if (scope == "GENERIC") != (device_model_id is None):
            raise ValueError("GENERIC assets must not have a device model owner")
        normalize_asset_source(
            source_type,
            source_brand,
            attribution_required,
            required=status == "AVAILABLE",
        )
        if status != "AVAILABLE":
            url = None
            storage_key = None

        with self.connection() as connection:
            existing = connection.execute(
                """
                SELECT id
                FROM device_asset
                WHERE device_model_id IS NOT DISTINCT FROM %s
                  AND asset_type = %s
                  AND scope = %s
                FOR UPDATE
                """,
                (device_model_id, asset_type, scope),
            ).fetchone()
            values = (
                device_model_id,
                asset_type,
                status,
                url,
                storage_key,
                sha256,
                width,
                height,
                mime_type,
                source_url,
                license_information,
                attribution,
                source_type,
                source_brand,
                attribution_required,
                asset_version,
            )
            if existing:
                connection.execute(
                    """
                    UPDATE device_asset
                    SET status = %s,
                        url = %s,
                        storage_key = %s,
                        sha256 = %s,
                        width = %s,
                        height = %s,
                        mime_type = %s,
                        source_url = COALESCE(%s, source_url),
                        license_information = COALESCE(%s, license_information),
                        attribution = COALESCE(%s, attribution),
                        source_type = COALESCE(%s, source_type),
                        source_brand = COALESCE(%s, source_brand),
                        attribution_required = COALESCE(%s, attribution_required),
                        asset_version = COALESCE(%s, asset_version),
                        updated_at = now()
                    WHERE id = %s
                    """,
                    (*values[2:], existing["id"]),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO device_asset (
                        device_model_id, asset_type, status, url, storage_key,
                        sha256, width, height, mime_type, source_url,
                        license_information, attribution, source_type, source_brand,
                        attribution_required, asset_version, scope
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (*values, scope),
                )


def migration_directory() -> Path:
    return Path(__file__).with_name("migrations")
