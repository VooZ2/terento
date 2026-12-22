"""One definition and one unit for open installation problems (audit H2).

Dashboard "Installation problems", the Installations "Open problems" KPI, the
Installations row counters and model detail all read the operation-level
Needs attention predicate from ``Database.installation_problem_counts``.
"""
import re
import unittest

from pglite_support import PGliteTestCase
from statistics_fixtures import FENIX_8, StatisticsRows
from terento_catalog.admin import dashboard_page, device_detail_page, diagnostics_page
from terento_catalog.admin_attention import attention_report
from terento_catalog.http_api import CatalogService

KPI = re.compile(r"data-stat='openProblems'>(?:<svg.*?</svg>)?(\d+)</strong>")
ROW = re.compile(r"data-identity='([^']+)'[^>]*data-errors='(\d+)'")


class InstallationProblemParityTests(PGliteTestCase):
    def setUp(self):
        super().setUp()
        self.rows = StatisticsRows(self.server)
        self.service = CatalogService(self.db)

    def installations(self):
        body = dashboard_page(
            self.service.compatibility_statistics(), {"username": "test"}, "csrf",
            diagnostic_summary=self.service.compatibility_diagnostic_summary(),
        ).decode()
        kpi = int(KPI.search(body).group(1))
        rows = {identity: int(count) for identity, count in ROW.findall(body)}
        return kpi, rows

    def seed_audit_scenario(self):
        batch = self.rows.uuid()
        for index in range(2):
            self.rows.diagnostic(operation_id=batch, map_result_index=index, selected_map_count=2,
                                 phase_outcome="FAILED", failure_stage="write",
                                 failure_code="INSTALL_FAILED_WRITE")
        self.rows.diagnostic(phase_outcome="FAILED", write_started=False, failure_stage="preflight",
                             failure_code="INSTALL_BLOCKED_UNKNOWN_INSTALL_SIZE")
        # A watch-side stop is history, not an open problem.
        self.rows.diagnostic(phase_outcome="FAILED", write_started=False, failure_stage="preflight",
                             failure_code="INSTALL_BLOCKED_INSUFFICIENT_SPACE")
        self.rows.diagnostic(phase_outcome="FAILED", failure_stage="write",
                             failure_code="INSTALL_FAILED_WRITE", linked_github_issue="#41")
        # Pre-install provider download failures are acquisition facts only.
        self.rows.diagnostic(phase_outcome="FAILED", write_started=False, failure_stage="download",
                             failure_code="INSTALL_BLOCKED_DOWNLOAD_FAILED")
        # Out-of-scope policy block and resolved work never enter open work.
        self.rows.diagnostic(phase_outcome="NOT_STARTED", write_started=False, failure_stage="preflight",
                             failure_code="INSTALL_BLOCKED_TERENTO_DEVICE_SCOPE",
                             statistics_exclusion_code="OUT_OF_SCOPE_PREWRITE")
        self.rows.diagnostic(phase_outcome="FAILED", failure_stage="write",
                             failure_code="INSTALL_FAILED_WRITE", diagnostic_status="RESOLVED")

    def test_dashboard_installations_and_model_detail_reconcile(self):
        self.seed_audit_scenario()
        dashboard = self.db.admin_review_summary()["installationIssues"]
        problems = self.db.installation_problem_counts()
        kpi, rows = self.installations()
        self.assertEqual(dashboard, 2)  # one batch + one pre-write catalog stop
        self.assertEqual(problems["total"], dashboard)
        self.assertEqual(kpi, dashboard)
        self.assertEqual(sum(rows.values()), kpi)
        self.assertEqual(rows[f"canonical:{FENIX_8}"], 2)
        self.assertEqual(self.db.admin_review_summary()["githubIssuesInProgress"], 1)
        self.assertEqual(self.db.installation_problem_counts(f"canonical:{FENIX_8}"),
                         {"total": 2, "byIdentity": {f"canonical:{FENIX_8}": 2}})
        self.assertEqual(self.db.installation_problem_counts("identity:absent")["total"], 0)
        self.assertEqual(
            self.service.compatibility_identity_history(device_id=FENIX_8),
            (self.service.compatibility_identity_details("ACTIVE", device_id=FENIX_8),
             self.service.compatibility_identity_details("RESOLVED", device_id=FENIX_8)),
        )

        device = {"id": FENIX_8, "model": "fēnix 8", "variant": "47 mm, AMOLED", "installationStats": {}}
        detail = device_detail_page(
            device, {"username": "test"}, "csrf",
            operations=self.service.compatibility_identity_details("ACTIVE", device_id=FENIX_8),
            resolved_operations=self.service.compatibility_identity_details("RESOLVED", device_id=FENIX_8),
            open_problem_count=self.service.installation_problem_count(f"canonical:{FENIX_8}"),
        ).decode()
        self.assertEqual(int(KPI.search(detail).group(1)), dashboard)
        self.assertIn("<strong>2 open problems</strong>", detail)

    def test_attention_read_lists_exactly_the_dashboard_open_problems(self):
        self.seed_audit_scenario()
        report = attention_report(self.service)
        problems = report["installationProblems"]
        self.assertEqual(report["counts"]["installationIssues"], 2)
        self.assertEqual(problems["total"], 2)
        self.assertEqual(len({item["operationKey"] for item in problems["items"]}), 2)
        self.assertEqual(sorted(item["issueTitle"].split(" — ")[-1] for item in problems["items"]),
                         ["INSTALL_BLOCKED_UNKNOWN_INSTALL_SIZE", "INSTALL_FAILED_WRITE"])
        self.assertIn("The catalog has no install size for this map",
                      [item["reason"] for item in problems["items"]])
        for section in ("updateProblems", "supportReports", "systemChecks"):
            self.assertNotEqual(report[section], {"available": False}, section)

    def test_dashboard_counts_open_failed_public_updates_without_an_issue(self):
        for number, (outcome, status, local, issue) in enumerate((
            ("FAILED", "ACTIVE", False, None), ("FAILED", "RESOLVED", False, None), ("FAILED", "ACTIVE", True, None),
            ("FAILED", "ACTIVE", False, "#12"), ("SUCCEEDED", "ACTIVE", False, None),
        )):
            self.sql(
                "INSERT INTO map_update_diagnostic (event_id, operation_id, occurred_at, provider, region, outcome, payload,"
                " is_local_test, diagnostic_status, linked_github_issue) VALUES (%s, %s, now(), 'bbbike', 'LTU', %s, '{}'::jsonb, %s, %s, %s)",
                (self.rows.uuid(), self.rows.uuid(), outcome, local, status, issue))
        self.assertEqual(self.db.open_failed_update_count(), 1)

    def test_prewrite_only_identity_stays_visible_and_counts(self):
        self.rows.diagnostic(canonical_device_model_id=None, identity_resolution_state="UNRESOLVED",
                             compatibility_identity="Venu X1", model="Venu X1", phase_outcome="FAILED",
                             write_started=False, failure_stage="preflight",
                             failure_code="INSTALL_BLOCKED_UNKNOWN_INSTALL_SIZE")
        self.rows.diagnostic()
        kpi, rows = self.installations()
        self.assertEqual(rows.get("identity:Venu X1"), 1)
        self.assertEqual(kpi, self.db.admin_review_summary()["installationIssues"])
        self.assertEqual(kpi, 1)
        body = diagnostics_page(
            self.service.compatibility_statistics(), {"username": "test"}, "csrf", identity="Venu X1",
            operations=self.service.compatibility_identity_details("ACTIVE", identity="Venu X1"),
            resolved_operations=[], unresolved_only=True,
            open_problem_count=self.service.installation_problem_count("identity:Venu X1"),
        ).decode()
        self.assertEqual(int(KPI.search(body).group(1)), 1)
        self.assertIn("data-tone='danger'", body.split("data-stat='openProblems'", 1)[0].rsplit("<div class='admin-metric'", 1)[1])

    def test_resolved_stop_before_write_of_an_unidentified_model_is_listed_once(self):
        # A resolved stop before write of a reported identity with no catalog
        # model has no row of its own; the one `Model not identified` row links
        # it to its unresolved history and changes no total (owner 2026-12-12).
        self.rows.diagnostic()
        before = dashboard_page(
            self.service.compatibility_statistics(), {"username": "test"}, "csrf",
            diagnostic_summary=self.service.compatibility_diagnostic_summary(),
        ).decode()
        self.assertNotIn("Model not identified", before)
        for index in range(2):
            self.rows.diagnostic(canonical_device_model_id=None, identity_resolution_state="UNRESOLVED",
                                 compatibility_identity="Edge 840 · Solar", model="Edge 840", variant="Solar",
                                 identity_assessment='{"state":"UNRESOLVED"}', map_result_index=index,
                                 phase_outcome="FAILED", write_started=False, failure_stage="preflight",
                                 failure_code="PREFLIGHT_MTP_READ_FAILED", diagnostic_status="RESOLVED")
        body = dashboard_page(
            self.service.compatibility_statistics(), {"username": "test"}, "csrf",
            diagnostic_summary=self.service.compatibility_diagnostic_summary(),
        ).decode()
        tiles = re.compile(r"data-stat='(attempts|successful|failed|openProblems)'>(?:<svg.*?</svg>)?(\d+)</strong>")
        self.assertEqual(dict(tiles.findall(body)), dict(tiles.findall(before)))
        self.assertEqual(body.count("installation-unidentified-row"), 1)
        row = body.split("installation-unidentified-row", 1)[1].split("</tr>", 1)[0]
        self.assertIn("href='/admin/diagnostics?identity=Edge+840+%C2%B7+Solar&amp;identity_scope=unresolved'", row)
        self.assertIn("· 2 not started", row)
        self.assertIn("data-attempts='0'", row)
        self.assertNotIn("identity:Edge 840 · Solar", dict(ROW.findall(body)))
        self.assertIn("2 variants", body)

    def test_legacy_and_unresolved_rows_of_one_identity_render_once(self):
        # The view keeps a legacy (no assessment) and an unresolved row for the
        # same reported identity; Installations renders one (audit #20).
        for assessment in (None, '{"state":"UNRESOLVED"}'):
            self.rows.diagnostic(canonical_device_model_id=None, identity_resolution_state="UNRESOLVED",
                                 compatibility_identity="Venu X1", model="Venu X1", identity_assessment=assessment,
                                 phase_outcome="FAILED", failure_stage="write", failure_code="INSTALL_FAILED_WRITE")
        view_rows = [row for row in self.service.compatibility_statistics() if row["model"] == "Venu X1"]
        self.assertEqual(len(view_rows), 2)
        body = dashboard_page(
            self.service.compatibility_statistics(), {"username": "test"}, "csrf",
            diagnostic_summary=self.service.compatibility_diagnostic_summary(),
        ).decode()
        rendered = ROW.findall(body)
        self.assertEqual([identity for identity, _ in rendered], ["identity:Venu X1"])
        self.assertEqual(sum(int(count) for _, count in rendered), int(KPI.search(body).group(1)))
        self.assertIn("data-attempts='2'", body)

    def test_identity_details_read_several_identities_in_one_query(self):
        for identity in ("Venu X1", "Edge 1050", "Instinct 3"):
            self.rows.diagnostic(canonical_device_model_id=None, identity_resolution_state="UNRESOLVED",
                                 compatibility_identity=identity, model=identity)
        rows = self.service.compatibility_identity_details("ACTIVE", identity=["Venu X1", "Edge 1050"])
        self.assertEqual(sorted(row["compatibility_identity"] for row in rows), ["Edge 1050", "Venu X1"])

    def test_operation_spanning_identities_counts_once(self):
        operation = self.rows.uuid()
        self.rows.diagnostic(operation_id=operation, map_result_index=0, selected_map_count=2,
                             phase_outcome="FAILED", failure_stage="write", failure_code="INSTALL_FAILED_WRITE")
        self.rows.diagnostic(operation_id=operation, map_result_index=1, selected_map_count=2,
                             canonical_device_model_id=None, identity_resolution_state="UNRESOLVED",
                             compatibility_identity="Unknown watch", phase_outcome="FAILED",
                             failure_stage="write", failure_code="INSTALL_FAILED_WRITE")
        problems = self.db.installation_problem_counts()
        kpi, rows = self.installations()
        self.assertEqual(problems["total"], 1)
        self.assertEqual(sum(problems["byIdentity"].values()), 1)
        self.assertEqual((kpi, sum(rows.values())), (1, 1))

    def test_linking_issue_moves_task_and_resolving_clears_it(self):
        operation = self.rows.uuid()
        self.rows.diagnostic(operation_id=operation, phase_outcome="FAILED", failure_stage="write",
                             failure_code="INSTALL_FAILED_WRITE")
        self.assertEqual(self.installations()[0], 1)
        self.server.query("UPDATE compatibility_evidence_event SET linked_github_issue='#7'")
        self.assertEqual(self.installations()[0], 0)
        self.assertEqual(self.db.admin_review_summary()["installationIssues"], 0)
        self.server.query("UPDATE compatibility_evidence_event SET linked_github_issue=NULL, diagnostic_status='RESOLVED'")
        self.assertEqual(self.installations()[0], 0)


if __name__ == "__main__":
    unittest.main()
