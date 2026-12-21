"""Open problems hold only what Terento must fix (owner rule 2026-12-21).

A failure the watch, its USB link or the user's setup caused is history and
keeps every attempt, failure and success count, but is not an open problem.
The SQL predicate and its Python mirror decide the same way, and every failure
names what went wrong.
"""
import json
import re
import unittest
from datetime import datetime, timedelta, timezone

from pglite_support import PGliteTestCase
from statistics_fixtures import FENIX_8, StatisticsRows
from terento_catalog.admin import dashboard_page
from terento_catalog.admin_attention import attention_report
from terento_catalog.http_api import CatalogService
from terento_catalog.installation_problems import (
    WATCH_SIDE_FAILURE_SQL,
    failure_cause,
    is_watch_side_failure,
)

KPI = re.compile(r"data-stat='openProblems'>(?:<svg.*?</svg>)?(\d+)</strong>")
TILES = re.compile(r"data-stat='(attempts|successful|failed)'>(?:<svg.*?</svg>)?(\d+)</strong>")


def context(**values):
    return {"boundary": "initial_snapshot", "classificationSource": "derived", "devicePresence": "unknown", **values}


PREWRITE = {"phase_outcome": "FAILED", "write_started": False, "failure_stage": "preflight"}
POSTWRITE = {"phase_outcome": "FAILED", "write_started": True}

# Watch-side failures: not open problems.
WATCH_SIDE = {
    "busy, Garmin Express Service running": {
        **PREWRITE, "failure_code": "INSTALL_FAILED_PREFLIGHT_MTP_READ",
        "failure_context": context(nativeCategory="session_open", nativeCodeNamespace="terento_snapshot",
                                   nativeResultCode=-5, retryCount=6, conflictingApps=["garmin_express_service"])},
    "watch not found": {
        **PREWRITE, "failure_code": "INSTALL_FAILED_PREFLIGHT_MTP_READ",
        "failure_context": context(nativeCategory="detection", nativeCodeNamespace="terento_snapshot",
                                   nativeResultCode=-2)},
    "watch full": {**PREWRITE, "failure_code": "INSTALL_BLOCKED_INSUFFICIENT_SPACE"},
    "unplugged": {**POSTWRITE, "failure_stage": "write", "failure_code": "INSTALL_FAILED_DEVICE_DISCONNECTED"},
    "USB I/O while writing": {
        **POSTWRITE, "failure_stage": "write", "failure_code": "INSTALL_FAILED_WRITE",
        "native_failure_code": "SEND_OBJECT_FAILED",
        "failure_context": context(boundary="write", nativeCodeNamespace="terento_map_write", nativeResultCode=-7,
                                   writeFailureStep="object_data", ptpResponseCode=0x02FF)},
    "read error in post-install check": {
        **POSTWRITE, "failure_stage": "verify", "failure_code": "INSTALL_BLOCKED_VERIFICATION_REQUIRED",
        "native_failure_code": "READBACK_FAILED",
        "failure_context": context(boundary="readback", nativeCodeNamespace="terento_map_verify", nativeResultCode=-9)},
}

# Terento-side or not proven watch-side: stay open problems.
TERENTO_SIDE = {
    "write not known to have stopped before writing": {
        "phase_outcome": "FAILED", "write_started": None, "failure_stage": "preflight",
        "failure_code": "INSTALL_FAILED_PREFLIGHT_MTP_READ",
        "failure_context": context(nativeCategory="session_open", nativeCodeNamespace="terento_snapshot",
                                   nativeResultCode=-5)},
    "file read failed before writing": {
        **PREWRITE, "failure_code": "INSTALL_FAILED_PREFLIGHT_MTP_READ",
        "failure_context": context(nativeCategory="inventory_read")},
    "older app, write step unknown": {
        **POSTWRITE, "failure_stage": "write", "failure_code": "INSTALL_FAILED_WRITE",
        "failure_context": context(boundary="write", nativeCodeNamespace="terento_map_write", nativeResultCode=-7)},
    "Terento refused the write": {
        **POSTWRITE, "failure_stage": "write", "failure_code": "INSTALL_FAILED_WRITE",
        "failure_context": context(boundary="write", nativeCodeNamespace="terento_map_write", nativeResultCode=-25)},
    "map differs after writing": {
        **POSTWRITE, "failure_stage": "verify", "failure_code": "INSTALL_BLOCKED_VERIFICATION_REQUIRED",
        "failure_context": context(boundary="readback", nativeCodeNamespace="terento_map_verify", nativeResultCode=-11)},
    "safety check before writing": {
        **PREWRITE, "failure_code": "INSTALL_FAILED_PROTECTION_VIOLATION",
        "failure_context": context(boundary="prewrite_protection", resultKind="protection_failed",
                                   protection={"protectionBoundary": "pre-write",
                                               "protectionReason": "inventory-ambiguous"})},
    "catalog checksum": {
        "phase_outcome": "FAILED", "write_started": False, "failure_stage": "source-validation",
        "failure_code": "INSTALL_BLOCKED_SOURCE_VALIDATION_FAILED"},
}

CAUSES = {
    "busy, Garmin Express Service running": "The watch was busy: Garmin Express Service was running",
    "watch not found": "The watch was not found before writing",
    "watch full": "Not enough free space on the watch",
    "unplugged": "The watch was disconnected",
    "USB I/O while writing": "The watch failed while the map was written (USB I/O error)",
    "read error in post-install check": "The watch failed to return the map during the post-install check",
    "write not known to have stopped before writing": "The watch did not answer before writing",
    "file read failed before writing": "Terento could not read the watch's files before writing",
    "older app, write step unknown": "Writing the map failed; this app version did not report why",
    "Terento refused the write": "Terento refused to write the map (internal safety check)",
    "map differs after writing": "The map on the watch differs from the downloaded file",
    "safety check before writing": "Safety check: the watch file list could not be read consistently",
    "catalog checksum": "The downloaded map did not match the catalog",
}


class WatchSideFailureRuleTests(unittest.TestCase):
    def test_python_rule_and_causes(self):
        for name, row in WATCH_SIDE.items():
            self.assertTrue(is_watch_side_failure(row), name)
        for name, row in TERENTO_SIDE.items():
            self.assertFalse(is_watch_side_failure(row), name)
        for name, row in {**WATCH_SIDE, **TERENTO_SIDE}.items():
            self.assertEqual(failure_cause(row), CAUSES[name], name)

    def test_no_other_app_and_unchecked_apps_read_differently(self):
        busy = dict(WATCH_SIDE["busy, Garmin Express Service running"])
        busy["failure_context"] = {**busy["failure_context"], "conflictingApps": []}
        self.assertEqual(failure_cause(busy), "The watch did not answer before writing (no other app was running)")
        busy["failure_context"] = {k: v for k, v in busy["failure_context"].items() if k != "conflictingApps"}
        self.assertEqual(failure_cause(busy), "The watch did not answer before writing")

    def test_a_success_and_a_consequence_have_no_cause(self):
        self.assertIsNone(failure_cause({"phase_outcome": "SUCCEEDED"}))
        self.assertIsNone(failure_cause({"phase_outcome": "NOT_STARTED",
                                         "failure_code": "INSTALL_NOT_STARTED_AFTER_EARLIER_FAILURE"}))


class WatchSideFailurePostgresTests(PGliteTestCase):
    def setUp(self):
        super().setUp()
        self.rows = StatisticsRows(self.server)
        self.service = CatalogService(self.db)

    def add(self, row, **overrides):
        # Recent, so the 7-day watch-side read sees it.
        values = {"occurred_at": datetime.now(timezone.utc) - timedelta(hours=1), **row, **overrides}
        if "failure_context" in values and values["failure_context"] is not None:
            values["failure_context"] = json.dumps(values["failure_context"])
        return self.rows.diagnostic(**values)

    def dashboard(self):
        return dashboard_page(
            self.service.compatibility_statistics(), {"username": "test"}, "csrf",
            diagnostic_summary=self.service.compatibility_diagnostic_summary(),
        ).decode()

    def test_sql_and_python_decide_the_same(self):
        ids = {}
        for name, row in {**WATCH_SIDE, **TERENTO_SIDE}.items():
            ids[self.add(row)] = name
        decided = {
            str(row["event_id"]): row["watch_side"] for row in self.server.query(
                "SELECT event_id, COALESCE(" + WATCH_SIDE_FAILURE_SQL + ", FALSE) AS watch_side "
                "FROM compatibility_evidence_event")
        }
        for event_id, name in ids.items():
            self.assertEqual(decided[event_id], name in WATCH_SIDE, name)

    def test_watch_side_failures_are_history_not_open_problems(self):
        self.rows.diagnostic(occurred_at=datetime.now(timezone.utc) - timedelta(hours=2))
        before = dict(TILES.findall(self.dashboard()))
        for row in WATCH_SIDE.values():
            self.add(row)
        body = self.dashboard()
        self.assertEqual(int(KPI.search(body).group(1)), 0)
        self.assertEqual(self.db.admin_review_summary()["installationIssues"], 0)
        self.assertEqual(self.db.installation_problem_counts()["total"], 0)
        report = attention_report(self.service)
        self.assertEqual(report["installationProblems"]["total"], 0)
        # Counts keep every failure that started writing: attempts and failures grow.
        after = dict(TILES.findall(body))
        written = sum(1 for row in WATCH_SIDE.values() if row["write_started"])
        self.assertEqual(int(after["failed"]), int(before["failed"]) + written)
        self.assertEqual(after["successful"], before["successful"])
        watch = report["watchSideFailures"]
        self.assertEqual((watch["days"], watch["total"]), (7, len(WATCH_SIDE)))
        self.assertEqual(watch["byAppVersion"][0]["watchSideFailures"], len(WATCH_SIDE))
        self.assertEqual(watch["byAppVersion"][0]["results"], len(WATCH_SIDE) + 1)

    def test_terento_side_failures_stay_open_and_name_their_cause(self):
        for row in TERENTO_SIDE.values():
            self.add(row)
        self.assertEqual(self.db.admin_review_summary()["installationIssues"], len(TERENTO_SIDE))
        self.assertEqual(int(KPI.search(self.dashboard()).group(1)), len(TERENTO_SIDE))
        reasons = sorted(item["reason"] for item in attention_report(self.service)["installationProblems"]["items"])
        self.assertEqual(reasons, sorted(CAUSES[name] for name in TERENTO_SIDE))

    def test_an_operation_with_one_terento_side_failure_stays_open_once(self):
        operation = self.rows.uuid()
        self.add(WATCH_SIDE["busy, Garmin Express Service running"], operation_id=operation,
                 map_result_index=0, selected_map_count=2)
        self.add(TERENTO_SIDE["catalog checksum"], operation_id=operation, map_result_index=1, selected_map_count=2)
        self.assertEqual(self.db.installation_problem_counts(),
                         {"total": 1, "byIdentity": {f"canonical:{FENIX_8}": 1}})
        item = attention_report(self.service)["installationProblems"]["items"][0]
        self.assertEqual(item["reason"], CAUSES["catalog checksum"])

    def test_resolved_and_local_watch_side_failures_change_nothing_else(self):
        self.add(WATCH_SIDE["watch full"], diagnostic_status="RESOLVED")
        self.add(WATCH_SIDE["watch full"], is_local_test=True)
        self.assertEqual(attention_report(self.service)["watchSideFailures"]["total"], 1)
        self.assertEqual(self.db.admin_review_summary()["installationIssues"], 0)


if __name__ == "__main__":
    unittest.main()
