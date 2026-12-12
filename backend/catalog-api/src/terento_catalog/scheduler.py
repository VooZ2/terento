from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from threading import Event, Thread

from .collect import collect_all_providers, official_provider_adapters
from .collect_devices import collect_devices_once
from .config import Settings
from .db import Database
from .github_downloads import collect_once as collect_github_downloads_once

LOGGER = logging.getLogger(__name__)
# One more collection of the providers that failed in the nightly cycle.
COLLECTION_RETRY_DELAY = timedelta(hours=6)
WEEKDAYS = {
    "MON": 0,
    "TUE": 1,
    "WED": 2,
    "THU": 3,
    "FRI": 4,
    "SAT": 5,
    "SUN": 6,
}


def run_schedule(database: Database, schedule_utc: str) -> None:
    weekday, hour, minute = _parse_schedule(schedule_utc)
    while True:
        now = datetime.now(timezone.utc)
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if weekday is None:
            if target <= now:
                target += timedelta(days=1)
        else:
            days_until_target = (weekday - now.weekday()) % 7
            if days_until_target == 0 and target <= now:
                days_until_target = 7
            target += timedelta(days=days_until_target)
        wait_seconds = max(1, (target - now).total_seconds())
        LOGGER.info("next metadata collection at %s", target.isoformat())
        _record_heartbeat(database, status="WAITING", next_run_at=target)
        time.sleep(wait_seconds)
        started_at = datetime.now(timezone.utc)
        _record_heartbeat(database, status="RUNNING", started_at=started_at)
        result = _run_scheduled_cycle(
            database,
            collect_device_catalog=target.weekday() == 0,
        )
        retry_failed_collections(database, result)


def _run_scheduled_cycle(database: Database, *, collect_device_catalog: bool) -> dict[str, object] | None:
    """Run scheduled maintenance alongside the existing catalog collection."""

    _run_compatibility_retention(database)
    result = run_collection_cycle(database, collect_device_catalog=collect_device_catalog)
    # A catalog or mapping change can make waiting identities resolvable.
    _run_identity_auto_resolution(database)
    return result


def retry_failed_collections(
    database: Database, result: dict[str, object] | None, *,
    adapters=None, wait=time.sleep,
) -> dict[str, dict[str, int | str]]:
    """Collect once more, COLLECTION_RETRY_DELAY after the nightly cycle, only
    the providers whose scheduled collection failed (a source can fail at
    03:00 UTC and answer later in the day). A provider whose page may be read only once a day is
    never retried; the provider lock and rate-limit cooldown still apply. A
    second failure waits for the next night."""

    providers = result.get("providers") if isinstance(result, dict) else None
    outcomes = dict(providers) if isinstance(providers, dict) else {}
    failed = {provider_id for provider_id, outcome in outcomes.items()
              if isinstance(outcome, dict) and outcome.get("status") != "SUCCEEDED"}
    retry = [adapter for adapter in (adapters if adapters is not None else official_provider_adapters())
             if adapter.definition.id in failed
             and not getattr(adapter.definition, "one_page_read_a_day", False)]
    if not retry:
        return {}
    wait(COLLECTION_RETRY_DELAY.total_seconds())
    retried = collect_all_providers(database, retry)
    outcomes.update(retried)
    status, error_summary = _collection_status(outcomes, result.get("deviceError"))
    _record_heartbeat(database, status=status, completed_at=datetime.now(timezone.utc),
                      error_summary=error_summary)
    return retried


def _run_compatibility_retention(database: Database) -> None:
    """Prune old compatibility evidence once per existing collector cycle."""

    try:
        deleted = database.prune_compatibility_events()
    except Exception:
        # A transient maintenance failure must not terminate the long-lived
        # collector; the next configured cycle retries the same retention job.
        LOGGER.exception("scheduled compatibility retention failed; next cycle will retry")
        return
    LOGGER.info("scheduled compatibility retention removed=%s", deleted)


def _run_identity_auto_resolution(database: Database) -> None:
    """Assign waiting identities (app reports and web installer records) that
    now resolve to one catalog model."""

    try:
        LOGGER.info("identity auto-resolution %s", database.auto_resolve_pending_identities())
    except Exception:
        LOGGER.exception("identity auto-resolution failed; next cycle will retry")
    try:
        LOGGER.info("web installer identity resolution %s", database.resolve_web_installer_identities())
    except Exception:
        LOGGER.exception("web installer identity resolution failed; next cycle will retry")


def run_collection_cycle(
    database: Database, *, collect_device_catalog: bool = True,
) -> dict[str, object]:
    """Run one isolated provider sweep plus the independent device collector."""

    outcomes = collect_all_providers(database, official_provider_adapters())
    failed_providers = sorted(
        provider_id
        for provider_id, result in outcomes.items()
        if result.get("status") != "SUCCEEDED"
    )
    device_error: str | None = None
    if collect_device_catalog:
        try:
            collect_devices_once(database)
        except Exception as exc:
            LOGGER.exception("scheduled Garmin device collection failed")
            device_error = f"{type(exc).__name__}: {str(exc)[:300]}"

    status, error_summary = _collection_status(outcomes, device_error)
    _record_heartbeat(
        database,
        status=status,
        completed_at=datetime.now(timezone.utc),
        error_summary=error_summary,
    )
    return {
        "status": status,
        "providers": outcomes,
        "deviceError": device_error,
    }


def _collection_status(outcomes: dict[str, dict], device_error: object) -> tuple[str, str | None]:
    failed_providers = sorted(
        provider_id for provider_id, result in outcomes.items()
        if result.get("status") != "SUCCEEDED"
    )
    if outcomes and len(failed_providers) == len(outcomes):
        status = "FAILED"
    elif failed_providers or device_error:
        status = "WARNING"
    else:
        status = "HEALTHY"
    problems: list[str] = []
    if failed_providers:
        problems.append("Catalog failed: " + ", ".join(failed_providers) + ".")
    if device_error:
        problems.append("Garmin device catalog failed: " + str(device_error))
    return status, " ".join(problems) or None


def _next_hour_boundary(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    return value.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def run_github_download_schedule(
    database: Database,
    stop: Event,
    *,
    collect=collect_github_downloads_once,
) -> None:
    """Collect immediately, then refresh the GitHub totals at each UTC hour."""
    while not stop.is_set():
        try:
            result = collect(database)
            LOGGER.info(
                "GitHub download collection stored=%s dmg=%s zip=%s releases=%s",
                result.get("stored"), result.get("dmg_total"),
                result.get("zip_total"), result.get("release_count"),
            )
        except Exception:
            LOGGER.exception("scheduled GitHub download collection failed; next cycle will retry")
        target = _next_hour_boundary(datetime.now(timezone.utc))
        LOGGER.info("next GitHub download collection at %s", target.isoformat())
        stop.wait(max(1, (target - datetime.now(timezone.utc)).total_seconds()))


def _record_heartbeat(database: Database, **values: object) -> None:
    try:
        database.record_scheduler_heartbeat(**values)
    except Exception:
        # Heartbeat observability must not suppress a future scheduled run.
        LOGGER.exception("scheduler heartbeat update failed")


def _parse_schedule(value: str) -> tuple[int | None, int, int]:
    parts = value.strip().upper().split()
    if len(parts) == 1:
        weekday = None
        time_text = parts[0]
    elif len(parts) == 2:
        weekday = WEEKDAYS.get(parts[0])
        time_text = parts[1]
        if weekday is None:
            raise RuntimeError("COLLECTOR_SCHEDULE_UTC must start with MON-SUN")
    else:
        raise RuntimeError("COLLECTOR_SCHEDULE_UTC must use [MON-SUN ]HH:MM")
    try:
        hour_text, minute_text = time_text.split(":", 1)
        hour, minute = int(hour_text), int(minute_text)
    except (ValueError, AttributeError) as exc:
        raise RuntimeError("COLLECTOR_SCHEDULE_UTC must use [MON-SUN ]HH:MM") from exc
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise RuntimeError("COLLECTOR_SCHEDULE_UTC must use a valid UTC time")
    return weekday, hour, minute


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings.from_env()
    database = Database(
        settings.database_url,
        connect_timeout_seconds=settings.database_connect_timeout_seconds,
    )
    stop = Event()
    download_worker = Thread(
        target=run_github_download_schedule,
        args=(database, stop),
        daemon=True,
        name="github-download-collector",
    )
    download_worker.start()
    from .provider_rechecks import run_worker
    recheck_worker = Thread(target=run_worker, args=(database, stop), daemon=True, name="provider-rechecks")
    recheck_worker.start()
    from .provider_monitoring import run_worker as run_health_worker
    health_worker = Thread(target=run_health_worker, args=(database, stop), daemon=True, name="provider-health")
    health_worker.start()
    from .map_preview.job import run_worker as run_preview_worker
    preview_worker = Thread(
        target=run_preview_worker,
        args=(database, stop, settings.map_preview_settings()),
        daemon=True,
        name="map-preview-renderer",
    )
    preview_worker.start()
    app_store_worker = None
    if settings.asc is not None:
        from .asc_stats import run_schedule as run_app_store_schedule
        app_store_worker = Thread(target=run_app_store_schedule, args=(database, stop, settings.asc),
                                  daemon=True, name="app-store-stats")
        app_store_worker.start()
    # Clears the waiting backlog right after a deploy restarts the scheduler.
    _run_identity_auto_resolution(database)
    try:
        run_schedule(database, settings.collector_schedule_utc)
    finally:
        stop.set()
        download_worker.join(timeout=12)
        recheck_worker.join(timeout=12)
        health_worker.join(timeout=12)
        preview_worker.join(timeout=12)
        if app_store_worker is not None:
            app_store_worker.join(timeout=12)


if __name__ == "__main__":
    main()
