from __future__ import annotations

import unittest
from datetime import datetime, timezone
from threading import Event
from types import SimpleNamespace
import unittest.mock
from unittest.mock import patch

from terento_catalog.collect import collect_all_providers, snapshot_release_evidence
from terento_catalog.config import Settings
from terento_catalog.scheduler import (
    _next_hour_boundary,
    _parse_schedule,
    COLLECTION_RETRY_DELAY,
    _run_scheduled_cycle,
    retry_failed_collections,
    run_collection_cycle,
    run_github_download_schedule,
)


class FakeSchedulerDatabase:
    def __init__(self) -> None:
        self.heartbeats = []
        self.definitions = []

    def record_scheduler_heartbeat(self, **values) -> None:
        self.heartbeats.append(values)

    def ensure_provider_definition(self, definition) -> None:
        self.definitions.append(definition.id)


class SchedulerTests(unittest.TestCase):
    def test_default_schedule_is_daily_at_0300_utc(self) -> None:
        with patch.dict("os.environ", {"DATABASE_URL": "postgresql://example"}, clear=True):
            self.assertEqual(Settings.from_env().collector_schedule_utc, "03:00")

    def test_weekly_schedule_is_parsed(self) -> None:
        self.assertEqual(_parse_schedule("MON 03:00"), (0, 3, 0))

    def test_legacy_time_only_schedule_remains_daily(self) -> None:
        self.assertEqual(_parse_schedule("03:00"), (None, 3, 0))

    def test_cycle_auto_resolves_identities_and_survives_its_failure(self) -> None:
        database = SimpleNamespace(
            prune_compatibility_events=lambda: 0,
            auto_resolve_pending_identities=unittest.mock.Mock(side_effect=[{"resolvedResults": 1}, RuntimeError]),
        )
        with patch("terento_catalog.scheduler.run_collection_cycle") as collection:
            _run_scheduled_cycle(database, collect_device_catalog=False)
            with self.assertLogs("terento_catalog.scheduler", level="ERROR"):
                _run_scheduled_cycle(database, collect_device_catalog=False)
        self.assertEqual(collection.call_count, 2)
        self.assertEqual(database.auto_resolve_pending_identities.call_count, 2)

    def test_github_download_schedule_aligns_to_the_next_utc_hour(self) -> None:
        self.assertEqual(
            _next_hour_boundary(datetime(2026, 9, 11, 20, 59, 45, tzinfo=timezone.utc)),
            datetime(2026, 9, 11, 21, tzinfo=timezone.utc),
        )
        self.assertEqual(
            _next_hour_boundary(datetime(2026, 9, 11, 20, 59, 45)),
            datetime(2026, 9, 11, 21, tzinfo=timezone.utc),
        )

    def test_github_download_schedule_collects_and_can_be_stopped(self) -> None:
        database = FakeSchedulerDatabase()
        stop = Event()
        calls = []

        def collect(value):
            calls.append(value)
            stop.set()
            return {"stored": True, "dmg_total": 4, "zip_total": 2, "release_count": 1}

        run_github_download_schedule(database, stop, collect=collect)
        self.assertEqual(calls, [database])

    def test_invalid_weekday_is_rejected(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "MON-SUN"):
            _parse_schedule("FUNDAY 03:00")

    def test_provider_collection_failure_does_not_stop_the_next_provider(self) -> None:
        database = FakeSchedulerDatabase()
        adapters = [
            SimpleNamespace(definition=SimpleNamespace(id="freizeitkarte")),
            SimpleNamespace(definition=SimpleNamespace(id="opentopomap")),
        ]
        with patch(
            "terento_catalog.collect.collect_provider_once",
            side_effect=[RuntimeError("FZK unavailable"), {"provider": "opentopomap", "packages": 177, "artifacts": 177, "runId": 2}],
        ) as collect:
            outcomes = collect_all_providers(database, adapters)
        self.assertEqual(collect.call_count, 2)
        self.assertEqual(outcomes["freizeitkarte"]["status"], "FAILED")
        self.assertEqual(outcomes["opentopomap"]["status"], "SUCCEEDED")

    def test_collection_cycle_retains_partial_failure_as_warning(self) -> None:
        database = FakeSchedulerDatabase()
        outcomes = {
            "freizeitkarte": {"status": "SUCCEEDED"},
            "opentopomap": {"status": "FAILED"},
        }
        with patch("terento_catalog.scheduler.official_provider_adapters", return_value=()), \
             patch("terento_catalog.scheduler.collect_all_providers", return_value=outcomes), \
             patch("terento_catalog.scheduler.collect_devices_once"):
            result = run_collection_cycle(database)
        self.assertEqual(result["status"], "WARNING")
        self.assertEqual(database.heartbeats[-1]["status"], "WARNING")
        self.assertIn("opentopomap", database.heartbeats[-1]["error_summary"])

    def test_daily_provider_cycle_does_not_run_weekly_device_collection(self) -> None:
        database = FakeSchedulerDatabase()
        outcomes = {
            "freizeitkarte": {"status": "SUCCEEDED"},
            "opentopomap": {"status": "SUCCEEDED"},
        }
        with patch("terento_catalog.scheduler.official_provider_adapters", return_value=()), \
             patch("terento_catalog.scheduler.collect_all_providers", return_value=outcomes), \
             patch("terento_catalog.scheduler.collect_devices_once") as collect_devices:
            result = run_collection_cycle(database, collect_device_catalog=False)
        collect_devices.assert_not_called()
        self.assertEqual(result["status"], "HEALTHY")

    def test_failed_providers_are_collected_once_more_after_the_delay(self) -> None:
        database = FakeSchedulerDatabase()
        adapters = [SimpleNamespace(definition=SimpleNamespace(id=provider_id))
                    for provider_id in ("freizeitkarte", "osmapa")]
        result = {"providers": {"freizeitkarte": {"status": "SUCCEEDED"}, "osmapa": {"status": "FAILED"}},
                  "deviceError": None}
        waits = []
        with patch("terento_catalog.scheduler.collect_all_providers",
                   return_value={"osmapa": {"status": "SUCCEEDED"}}) as collect:
            retried = retry_failed_collections(database, result, adapters=adapters, wait=waits.append)
        self.assertEqual(waits, [COLLECTION_RETRY_DELAY.total_seconds()])
        self.assertEqual(COLLECTION_RETRY_DELAY.total_seconds(), 6 * 3600)
        self.assertEqual([a.definition.id for a in collect.call_args.args[1]], ["osmapa"])
        self.assertEqual(retried, {"osmapa": {"status": "SUCCEEDED"}})
        self.assertEqual((database.heartbeats[-1]["status"], database.heartbeats[-1]["error_summary"]),
                         ("HEALTHY", None))

    def test_no_retry_when_all_succeeded_or_only_once_a_day_providers_failed(self) -> None:
        database = FakeSchedulerDatabase()
        adapters = [SimpleNamespace(definition=SimpleNamespace(id="freizeitkarte")),
                    SimpleNamespace(definition=SimpleNamespace(id="tmz", one_page_read_a_day=True))]
        for providers in ({"freizeitkarte": {"status": "SUCCEEDED"}},
                          {"freizeitkarte": {"status": "SUCCEEDED"}, "tmz": {"status": "FAILED"}}):
            waits = []
            with patch("terento_catalog.scheduler.collect_all_providers") as collect:
                self.assertEqual(retry_failed_collections(database, {"providers": providers},
                                                          adapters=adapters, wait=waits.append), {})
            collect.assert_not_called()
            self.assertEqual(waits, [])
        self.assertEqual(database.heartbeats, [])
        from terento_catalog.provider_catalog import KNOWN_PROVIDER_DEFINITIONS
        self.assertEqual({p for p, d in KNOWN_PROVIDER_DEFINITIONS.items() if d.one_page_read_a_day}, {"tmz"})

    def test_second_failure_or_rate_limit_waits_for_the_next_night(self) -> None:
        database = FakeSchedulerDatabase()
        adapters = [SimpleNamespace(definition=SimpleNamespace(id="osmapa"))]
        result = {"providers": {"osmapa": {"status": "FAILED"}}}
        # The cooldown gate raises before any request; the retry records it and stops.
        with patch("terento_catalog.collect.collect_provider_once",
                   side_effect=ValueError("Provider rate limit: retry after 2026-12-13T12:00:00+00:00")) as collect, \
             self.assertLogs("terento_catalog.collect", level="ERROR"):
            retried = retry_failed_collections(database, result, adapters=adapters, wait=lambda _: None)
        self.assertEqual(collect.call_count, 1)
        self.assertEqual(retried["osmapa"]["status"], "FAILED")
        self.assertEqual(database.heartbeats[-1]["status"], "FAILED")
        self.assertIn("osmapa", database.heartbeats[-1]["error_summary"])

    def test_release_evidence_is_deterministic_and_changes_with_provider_release(self) -> None:
        artifact = SimpleNamespace(
            id="map-main", source_url="https://provider.example/map.zip", source_proof=None,
            source_updated_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
        )
        package = SimpleNamespace(
            id="map", release="2026-09", release_id="2026-09",
            version_label="2026-09",
            source_updated_at=datetime(2026, 9, 1, tzinfo=timezone.utc),
            generated_at=None, artifacts=(artifact,),
        )
        snapshot = SimpleNamespace(packages=(package,))
        release, fingerprint = snapshot_release_evidence(snapshot)
        self.assertEqual(release, "2026-09")
        self.assertEqual(fingerprint, snapshot_release_evidence(snapshot)[1])
        artifact.source_proof = {"revision": "new-contour-source"}
        self.assertNotEqual(fingerprint, snapshot_release_evidence(snapshot)[1])
        artifact.source_proof = None
        changed_package = SimpleNamespace(**{**vars(package), "release": "2026-10"})
        self.assertNotEqual(
            fingerprint,
            snapshot_release_evidence(SimpleNamespace(packages=(changed_package,)))[1],
        )


if __name__ == "__main__":
    unittest.main()
