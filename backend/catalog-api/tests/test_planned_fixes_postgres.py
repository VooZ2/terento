"""A failure Terento has to fix is planned for one app version (migration 106).

A planned failure leaves Open problems and enters Planned fixes until it is
resolved. Its recorded result, statistics and history never change.
"""
import json
import unittest

from pglite_support import PGliteTestCase
from statistics_fixtures import FENIX_8, StatisticsRows
from terento_catalog.admin import _operation_state, device_detail_page, github_issue_queue_page, overview_page
from terento_catalog.admin_attention import attention_report
from terento_catalog.github_issue_sync import apply_closed_issue, apply_closed_update_issue
from terento_catalog.http_api import CatalogService

NOTE = "Terento asks again when the watch refuses the file"
BUSY = {"nativeCategory": "session_open", "nativeResultCode": -5}


class PlannedFixesTests(PGliteTestCase):
    def setUp(self):
        super().setUp()
        self.rows = StatisticsRows(self.server)
        self.service = CatalogService(self.db)
        self.admin = self.sql("INSERT INTO admin_user (username, password_hash) VALUES ('planner', 'x') RETURNING id")[0]["id"]

    def failure(self, **overrides):
        return self.rows.diagnostic(**{"phase_outcome": "FAILED", "failure_stage": "write",
                                       "failure_code": "INSTALL_FAILED_WRITE", **overrides})

    def update_failure(self, outcome="FAILED"):
        event_id = self.rows.uuid()
        self.sql("INSERT INTO map_update_diagnostic (event_id, operation_id, occurred_at, provider, region, outcome, payload, is_local_test)"
                 " VALUES (%s, %s, now(), 'bbbike', 'LTU', %s, '{}'::jsonb, FALSE)", (event_id, self.rows.uuid(), outcome))
        return event_id

    def key(self, event_id):
        row = self.sql("SELECT operation_id, map_result_index FROM compatibility_evidence_event WHERE event_id = %s", (event_id,))[0]
        return f"result:{row['operation_id']}:{row['map_result_index']}"

    def plan(self, event_id, version="1.4.1", note=NOTE):
        return self.db.plan_diagnostic(self.key(event_id), planned_version=version, note=note, admin_user_id=self.admin)

    def plan_update(self, event_id, version="1.4.1", note=NOTE):
        return self.db.review_update_diagnostic(event_id, action="plan", planned_version=version, resolution_note=note,
                                                admin_user_id=self.admin)

    def counts(self):
        summary = self.db.admin_review_summary()
        self.assertEqual(summary["installationIssues"], self.db.installation_problem_counts()["total"])
        return {"open": summary["installationIssues"], "openUpdates": self.db.open_failed_update_count(),
                "planned": summary["plannedFixes"], "issues": summary["githubIssuesInProgress"]}

    def stored(self, event_id, table="compatibility_evidence_event"):
        row = self.sql(f"SELECT diagnostic_status, diagnostic_workflow_status, planned_version, planned_note FROM {table}"
                       " WHERE event_id = %s", (event_id,))[0]
        return (row["diagnostic_status"], row["diagnostic_workflow_status"], row["planned_version"], row["planned_note"])

    def test_plan_moves_a_failure_from_open_to_planned_and_back(self):
        install, update = self.failure(), self.update_failure()
        evidence = "SELECT event_id, phase_outcome, write_started, failure_code FROM compatibility_evidence_event"
        before, statistics = self.sql(evidence), self.db.compatibility_statistics()
        self.assertEqual(self.counts(), {"open": 1, "openUpdates": 1, "planned": 0, "issues": 0})
        self.assertEqual(self.plan(install), 1)
        self.assertTrue(self.plan_update(update))
        self.assertEqual(self.counts(), {"open": 0, "openUpdates": 0, "planned": 2, "issues": 0})
        self.assertEqual(self.stored(install), ("ACTIVE", "PLANNED", "1.4.1", NOTE))
        self.assertEqual(self.stored(update, "map_update_diagnostic"), ("ACTIVE", "PLANNED", "1.4.1", NOTE))
        self.assertEqual(self.sql(evidence), before)
        self.assertEqual(self.db.compatibility_statistics(), statistics)
        # The same plan twice is one decision; a later version is another one.
        self.plan(install)
        self.plan_update(update)
        self.plan(install, "1.5.0")
        self.plan_update(update, "1.5.0")
        self.plan(install, None, None)
        self.plan_update(update, None, None)
        self.assertEqual(self.counts(), {"open": 1, "openUpdates": 1, "planned": 0, "issues": 0})
        self.assertEqual(self.stored(install), ("ACTIVE", "OPEN", None, None))
        audit = self.sql("SELECT previous_workflow_status, new_workflow_status, planned_version, resolution_note, changed_by"
                         " FROM compatibility_diagnostic_lifecycle_audit WHERE event_id = %s ORDER BY id", (install,))
        self.assertEqual([(row["previous_workflow_status"], row["new_workflow_status"], row["planned_version"]) for row in audit],
                         [("OPEN", "PLANNED", "1.4.1"), ("PLANNED", "PLANNED", "1.5.0"), ("PLANNED", "OPEN", None)])
        self.assertEqual((audit[0]["resolution_note"], audit[0]["changed_by"]), (NOTE, self.admin))
        self.assertEqual(len(self.sql("SELECT 1 FROM map_update_diagnostic_audit WHERE event_id = %s", (update,))), 3)

    def test_only_an_active_failure_can_be_planned(self):
        self.assertEqual(self.plan(self.rows.diagnostic()), 0)
        self.assertEqual(self.plan(self.failure(diagnostic_status="RESOLVED")), 0)
        with self.assertRaises(ValueError):
            self.plan_update(self.update_failure("SUCCEEDED"))
        failure = self.failure()
        for version, note in (("1.4", NOTE), ("v1.4.1", NOTE), ("1.4.1", " "), ("1.4.1", None), ("1.4.1", "x" * 501)):
            with self.assertRaises(ValueError):
                self.plan(failure, version, note)
        self.assertEqual(self.counts()["planned"], 0)

    def test_an_operation_with_one_undecided_failure_stays_open(self):
        operation = self.rows.uuid()
        first = self.failure(operation_id=operation, map_result_index=0, selected_map_count=2)
        second = self.failure(operation_id=operation, map_result_index=1, selected_map_count=2)
        self.plan(first)
        self.assertEqual(self.counts(), {"open": 1, "openUpdates": 0, "planned": 0, "issues": 0})
        item = attention_report(self.service)["installationProblems"]["items"][0]
        self.assertEqual(item["diagnosticIds"], [self.key(second)])
        self.plan(second)
        self.assertEqual(self.counts(), {"open": 0, "openUpdates": 0, "planned": 1, "issues": 0})

    def test_resolve_clears_the_plan_and_reopen_returns_to_open(self):
        install, update = self.failure(), self.update_failure()
        self.plan(install)
        self.plan_update(update)
        self.db.update_diagnostic_lifecycle(self.key(install), new_status="RESOLVED", resolution_reason="FIXED", admin_user_id=self.admin)
        self.db.review_update_diagnostic(update, action="resolve", resolution_reason="FIXED", admin_user_id=self.admin)
        self.assertEqual(self.counts(), {"open": 0, "openUpdates": 0, "planned": 0, "issues": 0})
        self.db.update_diagnostic_lifecycle(self.key(install), new_status="ACTIVE", admin_user_id=self.admin)
        self.db.review_update_diagnostic(update, action="reopen", admin_user_id=self.admin)
        self.assertEqual(self.stored(install), ("ACTIVE", "OPEN", None, None))
        self.assertEqual(self.stored(update, "map_update_diagnostic"), ("ACTIVE", "OPEN", None, None))
        self.assertEqual(self.counts(), {"open": 1, "openUpdates": 1, "planned": 0, "issues": 0})

    def test_a_linked_issue_keeps_the_plan_and_its_closure_resolves_it(self):
        install, update = self.failure(), self.update_failure()
        self.plan(install)
        self.plan_update(update)
        self.db.update_diagnostic_issue(self.key(install), linked_github_issue="#41", admin_user_id=self.admin)
        self.db.review_update_diagnostic(update, action="issue", linked_github_issue="#41", admin_user_id=self.admin)
        self.assertEqual(self.counts(), {"open": 0, "openUpdates": 0, "planned": 2, "issues": 0})
        self.assertEqual(self.db.compatibility_issue_queue_operations(), [])
        self.assertEqual(self.db.update_issue_queue_diagnostics(), [])
        with self.db.connection() as connection:
            self.assertEqual(apply_closed_issue(connection, 41, "completed"), 1)
            self.assertEqual(apply_closed_update_issue(connection, 41, "completed"), 1)
        self.assertEqual(self.stored(install)[0::2], ("RESOLVED", None))
        self.assertEqual(self.stored(update, "map_update_diagnostic")[0::2], ("RESOLVED", None))

    def test_a_planned_operation_is_never_also_a_github_issue(self):
        # A batch counts once: the issue page lists exactly the counted operations.
        def listed():
            return {str(row["operation_id"]) for row in self.db.compatibility_issue_queue_operations()}

        for other in ("SUCCEEDED", "NOT_STARTED", "FAILED"):
            with self.subTest(other=other):
                operation = self.rows.uuid()
                failed = self.failure(operation_id=operation, map_result_index=0, selected_map_count=2)
                second = self.rows.diagnostic(operation_id=operation, map_result_index=1, selected_map_count=2,
                                              phase_outcome=other, write_started=other != "NOT_STARTED")
                target = self.key(second) if other == "FAILED" else operation
                self.db.update_diagnostic_issue(target, linked_github_issue="#41", admin_user_id=self.admin)
                self.assertEqual((self.counts()["issues"], listed()), (1, {operation}))
                self.plan(failed)
                self.assertEqual((self.counts()["issues"], listed()), (0, set()))
                self.assertIn(operation, {str(row["operation_id"]) for row in self.db.planned_installation_details()})

    def test_different_plans_of_one_operation_are_all_shown(self):
        operation = self.rows.uuid()
        for index, (version, note) in enumerate((("1.4.1", "First fix"), ("1.5.0", "Second fix"))):
            self.plan(self.failure(operation_id=operation, map_result_index=index, selected_map_count=2), version, note)
        page = github_issue_queue_page(self.db.planned_installation_details(), [], {"username": "test"}, "csrf",
                                       update_diagnostics=[], planned=True).decode()
        for text in ("1.4.1<br>1.5.0", "First fix<br>Second fix", "Planned · 1.4.1, 1.5.0", "autocomplete='off' value=''"):
            self.assertIn(text, page)

    def test_earlier_code_can_still_resolve_a_planned_failure(self):
        install = self.failure()
        self.plan(install)
        self.sql("UPDATE compatibility_evidence_event SET diagnostic_status = 'RESOLVED', diagnostic_workflow_status = 'OPEN',"
                 " resolved_at = now() WHERE event_id = %s", (install,))
        self.assertEqual(self.counts()["planned"], 0)

    def test_planned_fixes_page_dashboard_and_attention_agree(self):
        install, update = self.failure(), self.update_failure()
        self.plan(install)
        self.plan_update(update, "1.5.0", "Update <b> keeps the old map")
        page = github_issue_queue_page(
            self.db.planned_installation_details(), [], {"username": "test"}, "csrf",
            update_diagnostics=self.db.update_issue_queue_diagnostics(planned=True), planned=True).decode()
        self.assertIn("<h1>Planned fixes</h1>", page)
        for text in (">1.4.1<", ">1.5.0<", "Planned · 1.4.1", NOTE, "Update &lt;b&gt; keeps the old map", "value='1.4.1'", "Remove plan"):
            self.assertIn(text, page)
        report = attention_report(self.service)
        self.assertEqual((report["counts"]["plannedFixes"], report["plannedFixes"]["total"]), (2, 2))
        self.assertEqual({(item["kind"], item["diagnosticId"], item["version"]) for item in report["plannedFixes"]["items"]},
                         {("INSTALL", self.key(install), "1.4.1"), ("UPDATE", update, "1.5.0")})
        self.assertEqual((report["installationProblems"]["total"], report["updateProblems"]["total"]), (0, 0))
        dashboard = overview_page({"review": self.db.admin_review_summary()}, {"username": "test"}, "csrf").decode()
        self.assertIn("/admin/review/planned", dashboard)

    def test_a_watch_side_stop_never_shows_an_open_review_state(self):
        # Regression: these rows read "Open" in Admin while Open problems was 0.
        batch = self.rows.uuid()
        self.rows.diagnostic(operation_id=batch, map_result_index=0, selected_map_count=2, phase_outcome="FAILED",
                             write_started=False, failure_stage="preflight", failure_code="INSTALL_FAILED_PREFLIGHT_MTP_READ",
                             failure_context=json.dumps(BUSY))
        self.rows.diagnostic(operation_id=batch, map_result_index=1, selected_map_count=2, phase_outcome="NOT_STARTED",
                             write_started=False, failure_stage=None, failure_code=None)
        self.assertEqual(self.counts()["open"], 0)
        operations = self.service.compatibility_identity_details("ACTIVE", device_id=FENIX_8)
        self.assertEqual(len(operations), 2)
        self.assertEqual(_operation_state(operations, resolved=False), "history")
        page = device_detail_page(
            {"id": FENIX_8, "model": "fēnix 8", "variant": "47 mm, AMOLED", "installationStats": {}},
            {"username": "test"}, "csrf", operations=operations, resolved_operations=[], open_problem_count=0).decode()
        self.assertNotIn("data-status='OPEN'", page)


if __name__ == "__main__":
    unittest.main()
